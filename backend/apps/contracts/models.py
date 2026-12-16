import uuid
from decimal import Decimal

from django.conf import settings
from django.db import models

from apps.core.models import TenantModel


class ContractType(TenantModel):
    """Catalogue des types de contrat PROPRE à l'entreprise. Aucune règle légale n'est codée ici : les types et leurs
    conséquences (durée maximale, renouvellements, préavis…) relèvent du pays et seront référencés avec leur source."""

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    code = models.CharField(max_length=40)
    label = models.CharField(max_length=150)
    is_fixed_term = models.BooleanField(default=False)  # impose une date de fin
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "contract_type"
        constraints = [models.UniqueConstraint(fields=["company", "code"], name="uq_contract_type_code")]


class Contract(TenantModel):
    # in_validation est réservé au moteur de workflows (phase 3) ; la phase 2 n'utilise que draft -> active.
    STATUS = [(s, s) for s in ("draft", "in_validation", "active", "suspended", "terminated")]

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    employee = models.ForeignKey("employees.Employee", on_delete=models.PROTECT, related_name="contracts")
    establishment = models.ForeignKey("tenants.Establishment", on_delete=models.PROTECT, related_name="+")
    position = models.ForeignKey("organization.JobPosition", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    contract_type = models.ForeignKey(ContractType, on_delete=models.PROTECT, related_name="+")
    start_date = models.DateField()
    end_date = models.DateField(null=True, blank=True)  # NULL = durée indéterminée
    trial_end_date = models.DateField(null=True, blank=True)
    working_time_rate = models.DecimalField(max_digits=5, decimal_places=4, default=Decimal("1.0000"))
    currency_code = models.CharField(max_length=3)
    status = models.CharField(max_length=20, choices=STATUS, default="draft")
    termination_reason = models.CharField(max_length=255, null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    version = models.PositiveIntegerField(default=1)

    class Meta:
        db_table = "contract"
        indexes = [models.Index(fields=["company", "employee", "start_date"], name="ix_contract_employee"),
                   models.Index(fields=["company", "status", "end_date"], name="ix_contract_status")]
        constraints = [
            models.UniqueConstraint(fields=["company", "id"], name="uq_contract_tenant"),
            models.CheckConstraint(condition=models.Q(status__in=["draft", "in_validation", "active", "suspended", "terminated"]),
                                   name="ck_contract_status"),
            models.CheckConstraint(condition=models.Q(end_date__isnull=True) | models.Q(end_date__gte=models.F("start_date")),
                                   name="ck_contract_dates"),
            models.CheckConstraint(condition=models.Q(trial_end_date__isnull=True) | models.Q(trial_end_date__gte=models.F("start_date")),
                                   name="ck_contract_trial"),
            models.CheckConstraint(condition=models.Q(working_time_rate__gt=0) & models.Q(working_time_rate__lte=1), name="ck_contract_rate"),
            # Quatre yeux, jusqu'en base : celui qui approuve n'est pas celui qui a créé.
            models.CheckConstraint(condition=models.Q(approved_by__isnull=True) | ~models.Q(approved_by=models.F("created_by")),
                                   name="ck_contract_four_eyes"),
        ]


class ContractSalary(TenantModel):
    """Rémunération datée. Un avenant AJOUTE une ligne (l'ancienne est close), jamais de modification du montant."""

    UNITS = [(u, u) for u in ("hour", "day", "week", "month", "year")]

    contract = models.ForeignKey(Contract, on_delete=models.PROTECT, related_name="salaries")
    base_amount = models.DecimalField(max_digits=18, decimal_places=4)  # devise du contrat ; Decimal, jamais float
    period_unit = models.CharField(max_length=10, choices=UNITS, default="month")
    valid_from = models.DateField()
    valid_to = models.DateField(null=True, blank=True)
    change_reason = models.CharField(max_length=255, null=True, blank=True)
    open_flag = models.GeneratedField(expression=models.Case(models.When(valid_to__isnull=True, then=models.Value(1)), default=None,
                                                             output_field=models.IntegerField(null=True)),
                                      output_field=models.IntegerField(null=True), db_persist=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "contract_salary"
        constraints = [
            models.UniqueConstraint(fields=["contract", "valid_from"], name="uq_salary_from"),
            models.UniqueConstraint(fields=["contract", "open_flag"], name="uq_salary_open"),
            models.CheckConstraint(condition=models.Q(base_amount__gte=0), name="ck_salary_amount"),
            models.CheckConstraint(condition=models.Q(period_unit__in=["hour", "day", "week", "month", "year"]), name="ck_salary_unit"),
            models.CheckConstraint(condition=models.Q(valid_to__isnull=True) | models.Q(valid_to__gte=models.F("valid_from")),
                                   name="ck_salary_dates"),
        ]


class ContractTypeRule(TenantModel):
    """Règle d'un type de contrat (durée maximale, renouvellements, essai, préavis).

    AUCUNE valeur n'est fournie par le produit : c'est l'entreprise qui la saisit, avec sa SOURCE (`source_url`).
    Une règle n'est APPLIQUÉE que si son statut est `sourced` ou `validated` (une source est alors obligatoire, en base)
    — conformément à la règle du dépôt : jamais de valeur légale sans source citée."""

    KINDS = [("max_duration_months", "max_duration_months"), ("max_renewals", "max_renewals"),
             ("trial_max_days", "trial_max_days"), ("notice_days", "notice_days")]
    STATUS = [("draft", "draft"), ("sourced", "sourced"), ("validated", "validated")]
    ENFORCED = ("max_duration_months", "max_renewals", "trial_max_days")  # notice_days : information, non appliquée

    contract_type = models.ForeignKey(ContractType, on_delete=models.PROTECT, related_name="rules")
    kind = models.CharField(max_length=30, choices=KINDS)
    value = models.PositiveIntegerField()
    status = models.CharField(max_length=10, choices=STATUS, default="draft")
    source_url = models.CharField(max_length=500, blank=True, default="")
    note = models.CharField(max_length=255, blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "contract_type_rule"
        constraints = [
            models.UniqueConstraint(fields=["contract_type", "kind"], name="uq_contract_type_rule"),
            models.CheckConstraint(condition=models.Q(kind__in=["max_duration_months", "max_renewals", "trial_max_days", "notice_days"]),
                                   name="ck_rule_kind"),
            models.CheckConstraint(condition=models.Q(status="draft") | ~models.Q(source_url=""), name="ck_rule_sourced_has_url"),
        ]


class ContractAmendment(TenantModel):
    """Avenant de durée (prolongation) : ajout seul, avec motif et auteur."""

    contract = models.ForeignKey(Contract, on_delete=models.PROTECT, related_name="amendments")
    kind = models.CharField(max_length=20, default="extension")
    previous_end_date = models.DateField()
    new_end_date = models.DateField()
    reason = models.CharField(max_length=255)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "contract_amendment"
        constraints = [models.CheckConstraint(condition=models.Q(new_end_date__gt=models.F("previous_end_date")), name="ck_amendment_extends")]
