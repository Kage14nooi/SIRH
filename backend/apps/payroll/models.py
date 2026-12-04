"""Modèles de la paie. Tout hérite de TenantModel (isolation par entreprise).

`employee_ref` est une référence entière SANS clé étrangère : le module Employés (phase 2) n'existe pas encore.
Lors de la phase 2, une migration ajoutera la FK vers `employee` (voir docs/payroll-engine.md §10).
"""
import uuid

from django.conf import settings
from django.db import models
from django.db.models import F, Q

from apps.core.models import TenantModel
from apps.localization.models import RuleSet


class Immutable(Exception):
    """Écriture refusée : la donnée est figée (exécution approuvée/payée/clôturée, ou historique)."""


class PayrollPeriod(TenantModel):
    STATUS = [("open", "open"), ("closed", "closed")]

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    start_date = models.DateField()
    end_date = models.DateField()
    status = models.CharField(max_length=10, choices=STATUS, default="open")

    class Meta:
        db_table = "payroll_period"
        constraints = [
            models.UniqueConstraint(fields=["company", "start_date", "end_date"], name="uq_period_dates"),
            models.CheckConstraint(condition=Q(end_date__gte=F("start_date")), name="ck_period_dates"),
            models.CheckConstraint(condition=Q(status__in=["open", "closed"]), name="ck_period_status"),
        ]


class PayrollEmployeeInput(TenantModel):
    """Éléments de paie saisis par le gestionnaire, EN ATTENDANT que les modules Contrats, Congés et Présences
    alimentent le moteur (phases 2 à 4). Un `PayrollInputsProvider` remplacera cette saisie manuelle."""

    period = models.ForeignKey(PayrollPeriod, on_delete=models.PROTECT, related_name="employee_inputs")
    employee_ref = models.BigIntegerField()
    data = models.JSONField()  # base_salary, working_days, absences, heures, éléments (voir engine.types.parse_inputs)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "payroll_employee_input"
        constraints = [models.UniqueConstraint(fields=["period", "employee_ref"], name="uq_input_period_employee")]


class PayrollRun(TenantModel):
    STATUS = [(s, s) for s in ("draft", "calculated", "in_review", "approved", "paid", "closed")]
    LOCKED = ("approved", "paid", "closed")

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    period = models.ForeignKey(PayrollPeriod, on_delete=models.PROTECT, related_name="runs")
    rule_set = models.ForeignKey(RuleSet, on_delete=models.PROTECT, related_name="+")  # version FIGÉE pour ce run
    is_simulation = models.BooleanField(default=False)  # dry-run : ni approbation, ni paiement
    status = models.CharField(max_length=20, choices=STATUS, default="draft")
    idempotency_key = models.CharField(max_length=64)
    error_summary = models.JSONField(null=True, blank=True)
    reject_reason = models.CharField(max_length=500, blank=True, default="")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    approved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    paid_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    calculated_at = models.DateTimeField(null=True, blank=True)
    submitted_at = models.DateTimeField(null=True, blank=True)
    approved_at = models.DateTimeField(null=True, blank=True)
    paid_at = models.DateTimeField(null=True, blank=True)
    closed_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    version = models.PositiveIntegerField(default=1)  # verrou optimiste des transitions
    # Garantit UN seul run officiel (non simulation) approuvé/payé/clos par période. NULL ailleurs : unicité ignorée.
    official_period_id = models.GeneratedField(
        expression=models.Case(
            models.When(Q(is_simulation=False, status__in=["approved", "paid", "closed"]), then=F("period_id")),
            default=None, output_field=models.BigIntegerField(null=True),
        ),
        output_field=models.BigIntegerField(null=True), db_persist=True,
    )

    class Meta:
        db_table = "payroll_run"
        indexes = [models.Index(fields=["company", "period", "status"], name="ix_run_period")]
        constraints = [
            models.UniqueConstraint(fields=["company", "idempotency_key"], name="uq_run_idempotency"),
            models.UniqueConstraint(fields=["company", "official_period_id"], name="uq_run_official"),
            models.CheckConstraint(
                condition=Q(status__in=["draft", "calculated", "in_review", "approved", "paid", "closed"]), name="ck_run_status"
            ),
            # Une simulation n'avance jamais au-delà du calcul : jamais approuvée, jamais payée.
            models.CheckConstraint(condition=Q(is_simulation=False) | Q(status__in=["draft", "calculated"]), name="ck_run_simulation"),
            # SÉPARATION DES TÂCHES, imposée par la base (pas seulement par le code) :
            models.CheckConstraint(
                condition=Q(approved_by__isnull=True) | ~Q(approved_by=F("created_by")), name="ck_run_approver_not_creator"
            ),
            models.CheckConstraint(
                condition=Q(paid_by__isnull=True)
                | (~Q(paid_by=F("created_by")) & ~Q(paid_by=F("approved_by")) & Q(approved_by__isnull=False)),
                name="ck_run_payer_distinct",
            ),
            models.CheckConstraint(
                condition=~Q(status="closed") | (Q(approved_by__isnull=False) & Q(paid_by__isnull=False) & Q(closed_at__isnull=False)),
                name="ck_run_closed",
            ),
        ]

    @property
    def locked(self) -> bool:
        return self.status in self.LOCKED


class _RunLocked(models.Model):
    """Données dérivées d'un run : figées dès que le run est approuvé, payé ou clos (une paie close est immuable)."""

    class Meta:
        abstract = True

    def _run_status(self) -> str | None:
        raise NotImplementedError

    def _guard(self):
        if self._run_status() in PayrollRun.LOCKED:
            raise Immutable("Exécution de paie verrouillée : toute correction passe par une régularisation sur la période suivante.")

    def save(self, *args, **kwargs):
        self._guard()  # création comprise : on n'ajoute rien à un run verrouillé
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        self._guard()
        return super().delete(*args, **kwargs)


class PayrollInputSnapshot(_RunLocked, TenantModel):
    """Entrées FIGÉES du calcul (reproductibilité) + empreinte SHA-256 (détection d'altération)."""

    run = models.ForeignKey(PayrollRun, on_delete=models.CASCADE, related_name="snapshots")
    employee_ref = models.BigIntegerField()
    inputs = models.JSONField()
    checksum = models.CharField(max_length=64)

    class Meta:
        db_table = "payroll_input_snapshot"
        constraints = [models.UniqueConstraint(fields=["run", "employee_ref"], name="uq_snapshot")]

    def _run_status(self):
        return PayrollRun.unscoped.filter(pk=self.run_id).values_list("status", flat=True).first()


class PayrollCalculation(TenantModel):
    """HISTORIQUE des calculs : une ligne par tentative, jamais modifiée ni supprimée (append-only).
    Contient tout ce qu'il faut pour comprendre et rejouer : période, salarié, entrées, version et empreinte des
    règles, paramètres, résultats intermédiaires (trace) et résultat final."""

    run = models.ForeignKey(PayrollRun, on_delete=models.PROTECT, related_name="calculations")
    employee_ref = models.BigIntegerField()
    attempt = models.PositiveIntegerField()
    period_start = models.DateField()
    period_end = models.DateField()
    inputs = models.JSONField()
    inputs_checksum = models.CharField(max_length=64)
    rule_set = models.ForeignKey(RuleSet, on_delete=models.PROTECT, related_name="+")
    rules_checksum = models.CharField(max_length=64)
    engine_version = models.CharField(max_length=20)
    parameters = models.JSONField()
    trace = models.JSONField()
    lines = models.JSONField()
    totals = models.JSONField()
    controls = models.JSONField()
    has_errors = models.BooleanField(default=False)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "payroll_calculation"
        constraints = [models.UniqueConstraint(fields=["run", "employee_ref", "attempt"], name="uq_calculation_attempt")]
        indexes = [models.Index(fields=["company", "employee_ref", "created_at"], name="ix_calc_employee")]

    def save(self, *args, **kwargs):
        if self.pk:
            raise Immutable("L'historique de calcul est immuable.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise Immutable("L'historique de calcul est immuable.")


class Payslip(_RunLocked, TenantModel):
    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    run = models.ForeignKey(PayrollRun, on_delete=models.CASCADE, related_name="payslips")
    employee_ref = models.BigIntegerField()
    contract_ref = models.BigIntegerField(null=True, blank=True)  # FK vers contract en phase 2
    currency_code = models.CharField(max_length=3)
    gross_amount = models.DecimalField(max_digits=18, decimal_places=4)
    net_amount = models.DecimalField(max_digits=18, decimal_places=4)
    employer_cost = models.DecimalField(max_digits=18, decimal_places=4)
    calculation = models.ForeignKey(PayrollCalculation, on_delete=models.PROTECT, related_name="payslips")
    file_ref = models.CharField(max_length=255, null=True, blank=True)  # PDF : plus tard (stockage objets)
    file_sha256 = models.CharField(max_length=64, null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "payslip"
        constraints = [models.UniqueConstraint(fields=["run", "employee_ref"], name="uq_payslip_run_employee")]
        indexes = [models.Index(fields=["company", "employee_ref"], name="ix_payslip_employee")]

    def _run_status(self):
        return PayrollRun.unscoped.filter(pk=self.run_id).values_list("status", flat=True).first()


class PayslipLine(_RunLocked, TenantModel):
    KINDS = [(k, k) for k in ("earning", "contribution_employee", "contribution_employer", "tax", "deduction", "regularization", "info")]

    payslip = models.ForeignKey(Payslip, on_delete=models.CASCADE, related_name="lines")
    line_no = models.PositiveSmallIntegerField()
    code = models.CharField(max_length=40)
    label = models.CharField(max_length=150)
    kind = models.CharField(max_length=25, choices=KINDS)
    category = models.CharField(max_length=20, null=True, blank=True)
    base_amount = models.DecimalField(max_digits=18, decimal_places=4, null=True, blank=True)
    rate = models.DecimalField(max_digits=9, decimal_places=6, null=True, blank=True)
    amount = models.DecimalField(max_digits=18, decimal_places=4)  # effet SIGNÉ sur le net
    rule_ref = models.CharField(max_length=100, null=True, blank=True)  # traçabilité : règle source
    regularizes_line = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="regularized_by")

    class Meta:
        db_table = "payslip_line"
        constraints = [
            models.UniqueConstraint(fields=["payslip", "line_no"], name="uq_line_no"),
            models.CheckConstraint(
                condition=Q(kind__in=["earning", "contribution_employee", "contribution_employer", "tax", "deduction", "regularization", "info"]),
                name="ck_line_kind",
            ),
            # Une régularisation POINTE la ligne corrigée ; aucune autre ligne ne le fait.
            models.CheckConstraint(
                condition=(Q(kind="regularization") & Q(regularizes_line__isnull=False))
                | (~Q(kind="regularization") & Q(regularizes_line__isnull=True)),
                name="ck_line_regularization",
            ),
        ]

    def _run_status(self):
        return PayrollRun.unscoped.filter(pk=self.payslip.run_id).values_list("status", flat=True).first()


class PayrollPayment(TenantModel):
    """Exécution du paiement (étape distincte de la préparation et de l'approbation). Une par run."""

    run = models.OneToOneField(PayrollRun, on_delete=models.PROTECT, related_name="payment")
    amount = models.DecimalField(max_digits=18, decimal_places=4)  # somme des nets des bulletins
    currency_code = models.CharField(max_length=3)
    reference = models.CharField(max_length=100)  # référence de l'ordre de virement / du fichier bancaire
    idempotency_key = models.CharField(max_length=64)
    paid_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    paid_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "payroll_payment"
        constraints = [models.UniqueConstraint(fields=["company", "idempotency_key"], name="uq_payment_idempotency")]

    def save(self, *args, **kwargs):
        if self.pk:
            raise Immutable("Un paiement enregistré est immuable.")
        super().save(*args, **kwargs)


class PayrollRegularization(TenantModel):
    """Correction d'une ligne d'une période CLOSE, à appliquer dans une période OUVERTE ultérieure."""

    employee_ref = models.BigIntegerField()
    original_line = models.ForeignKey(PayslipLine, on_delete=models.PROTECT, related_name="+")
    target_period = models.ForeignKey(PayrollPeriod, on_delete=models.PROTECT, related_name="regularizations")
    kind = models.CharField(max_length=10)  # earning | deduction
    category = models.CharField(max_length=20)
    amount = models.DecimalField(max_digits=18, decimal_places=4)  # signé (voir engine.types.RegularizationInput)
    reason = models.CharField(max_length=500)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    applied_run = models.ForeignKey(PayrollRun, null=True, blank=True, on_delete=models.PROTECT, related_name="+")

    class Meta:
        db_table = "payroll_regularization"
        constraints = [
            models.CheckConstraint(condition=Q(kind__in=["earning", "deduction"]), name="ck_reg_kind"),
            models.CheckConstraint(condition=~Q(reason=""), name="ck_reg_reason"),
        ]
