import uuid
from decimal import Decimal

from django.conf import settings
from django.db import models

from apps.core.models import TenantModel


class LeaveType(TenantModel):
    """Catalogue PROPRE à l'entreprise. Aucun droit légal (durée, acquisition, plafond) n'est codé : le crédit des soldes
    est saisi par les RH ; les règles d'acquisition par pays viendront des packs pays, avec source et statut."""

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    code = models.CharField(max_length=40)
    label = models.CharField(max_length=150)
    is_paid = models.BooleanField(default=True)
    requires_balance = models.BooleanField(default=True)  # False : pas de décompte (ex. absence sans solde)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "leave_type"
        constraints = [models.UniqueConstraint(fields=["company", "code"], name="uq_leave_type_code")]


class LeaveRequest(TenantModel):
    STATUS = [(s, s) for s in ("pending", "approved", "rejected", "cancelled")]

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    employee = models.ForeignKey("employees.Employee", on_delete=models.PROTECT, related_name="+")
    leave_type = models.ForeignKey(LeaveType, on_delete=models.PROTECT, related_name="+")
    start_date = models.DateField()
    end_date = models.DateField()
    days = models.DecimalField(max_digits=6, decimal_places=2)  # jours décomptés, saisis : aucun calendrier de jours ouvrés codé
    reason = models.CharField(max_length=255, blank=True, default="")  # peut être sensible : jamais dans l'outbox
    status = models.CharField(max_length=15, choices=STATUS, default="pending")
    workflow_instance = models.ForeignKey("workflows.WorkflowInstance", null=True, on_delete=models.PROTECT, related_name="+")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "leave_request"
        indexes = [models.Index(fields=["company", "employee", "start_date"], name="ix_leave_req_employee"),
                   models.Index(fields=["company", "status"], name="ix_leave_req_status")]
        constraints = [
            models.CheckConstraint(condition=models.Q(status__in=["pending", "approved", "rejected", "cancelled"]), name="ck_leave_req_status"),
            models.CheckConstraint(condition=models.Q(end_date__gte=models.F("start_date")), name="ck_leave_req_dates"),
            models.CheckConstraint(condition=models.Q(days__gt=Decimal("0")), name="ck_leave_req_days"),
        ]


class LeaveLedgerEntry(TenantModel):
    """Journal des soldes en AJOUT SEUL : le solde est la somme des écritures. On corrige par une écriture inverse."""

    KINDS = [(k, k) for k in ("credit", "adjustment", "debit", "reversal")]

    employee = models.ForeignKey("employees.Employee", on_delete=models.PROTECT, related_name="+")
    leave_type = models.ForeignKey(LeaveType, on_delete=models.PROTECT, related_name="+")
    days = models.DecimalField(max_digits=7, decimal_places=2)  # signé
    kind = models.CharField(max_length=12, choices=KINDS)
    request = models.ForeignKey(LeaveRequest, null=True, blank=True, on_delete=models.PROTECT, related_name="ledger")
    reason = models.CharField(max_length=255, blank=True, default="")
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "leave_ledger_entry"
        indexes = [models.Index(fields=["company", "employee", "leave_type"], name="ix_leave_ledger_balance")]
        constraints = [
            models.CheckConstraint(condition=models.Q(kind__in=["credit", "adjustment", "debit", "reversal"]), name="ck_leave_ledger_kind"),
            models.CheckConstraint(condition=~models.Q(days=Decimal("0")), name="ck_leave_ledger_nonzero"),
        ]
