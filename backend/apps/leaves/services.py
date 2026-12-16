"""Écritures des congés. Le décompte passe par un journal en ajout seul ; la validation par le moteur de workflows
(code `leave.request`) ; les jours en attente sont RÉSERVÉS (le disponible = solde - demandes en attente).
Aucune règle légale : types propres à l'entreprise, crédits saisis, jours décomptés saisis."""
from datetime import date
from decimal import Decimal

from django.db import IntegrityError, transaction
from django.db.models import Sum

from apps.core import events
from apps.core.exceptions import DomainError
from apps.core.tenant_context import require_tenant_id
from apps.employees import selectors as emp
from apps.employees.models import Employee
from apps.workflows import services as workflows

from .models import LeaveLedgerEntry, LeaveRequest, LeaveType

WORKFLOW_CODE = "leave.request"
HALF = Decimal("0.5")


def _err(message, code):
    raise DomainError(message, code=f"leaves.{code}")


# ------------------------------------------------------------------------------------------ Types

@transaction.atomic
def create_type(*, code: str, label: str, is_paid: bool = True, requires_balance: bool = True) -> LeaveType:
    require_tenant_id()
    ltype = LeaveType(code=code, label=label, is_paid=is_paid, requires_balance=requires_balance)
    ltype.full_clean(exclude=["company"], validate_unique=False)
    try:
        with transaction.atomic():
            ltype.save()
    except IntegrityError:
        _err("Ce code de type existe déjà.", "type_code_taken")
    events.publish("leave_type.created", aggregate_type="leave_type", aggregate_id=ltype.id, changes={"code": code})
    return ltype


@transaction.atomic
def update_type(ltype: LeaveType, *, label=None, is_active=None) -> LeaveType:
    if label is not None:
        ltype.label = label
    if is_active is not None:
        ltype.is_active = is_active
    ltype.save()
    events.publish("leave_type.updated", aggregate_type="leave_type", aggregate_id=ltype.id)
    return ltype


# ------------------------------------------------------------------------------------------ Soldes

def balance(employee_id: int, leave_type_id: int) -> Decimal:
    return LeaveLedgerEntry.objects.filter(employee_id=employee_id, leave_type_id=leave_type_id).aggregate(s=Sum("days"))["s"] or Decimal("0")


def reserved(employee_id: int, leave_type_id: int) -> Decimal:
    return LeaveRequest.objects.filter(employee_id=employee_id, leave_type_id=leave_type_id, status="pending").aggregate(s=Sum("days"))["s"] or Decimal("0")


def available(employee_id: int, leave_type_id: int) -> Decimal:
    return balance(employee_id, leave_type_id) - reserved(employee_id, leave_type_id)


def _entry(*, employee, ltype, days, kind, actor=None, request=None, reason=""):
    return LeaveLedgerEntry.objects.create(employee=employee, leave_type=ltype, days=days, kind=kind, request=request,
                                           reason=reason[:255], created_by=actor)


@transaction.atomic
def adjust_balance(*, actor, employee_public_id, leave_type_public_id, days: Decimal, reason: str, kind: str = "credit") -> LeaveLedgerEntry:
    """Crédit (acquisition saisie par les RH) ou correction signée. Le motif reste dans le journal, pas dans l'outbox."""
    require_tenant_id()
    try:
        employee = Employee.objects.get(public_id=employee_public_id)
        ltype = LeaveType.objects.get(public_id=leave_type_public_id)
    except (Employee.DoesNotExist, LeaveType.DoesNotExist):
        _err("Employé ou type de congé introuvable.", "not_found")
    if days == 0 or days % HALF != 0:
        _err("Le nombre de jours doit être non nul, par pas de 0,5.", "days_invalid")
    if kind == "credit" and days < 0:
        _err("Un crédit est positif ; utiliser une correction pour retirer des jours.", "days_invalid")
    if not reason.strip():
        _err("Un motif est obligatoire.", "reason_required")
    entry = _entry(employee=employee, ltype=ltype, days=days, kind=kind, actor=actor, reason=reason)
    events.publish("leave_balance.adjusted", aggregate_type="leave_ledger", aggregate_id=entry.id, changes={"kind": kind, "days": str(days)})
    return entry


# ------------------------------------------------------------------------------------------ Demandes

@transaction.atomic
def request_leave(*, actor, leave_type_public_id, start_date: date, end_date: date, days: Decimal, reason: str = "") -> LeaveRequest:
    require_tenant_id()
    me = emp.own_employee(actor)
    if me is None:
        _err("Votre compte n'est pas rattaché à un dossier employé.", "no_employee")
    me = Employee.objects.select_for_update().get(pk=me.pk)  # sérialise les demandes d'un même employé (solde, chevauchement)
    if me.status != "active":
        _err("Seul un employé actif peut poser un congé.", "employee_not_active")
    try:
        ltype = LeaveType.objects.get(public_id=leave_type_public_id, is_active=True)
    except LeaveType.DoesNotExist:
        _err("Type de congé introuvable ou inactif.", "type_not_found")
    if end_date < start_date:
        _err("La date de fin précède le début.", "dates_invalid")
    if days <= 0 or days % HALF != 0 or days > (end_date - start_date).days + 1:
        _err("Jours décomptés invalides : positifs, par pas de 0,5, au plus la durée de la période.", "days_invalid")
    if LeaveRequest.objects.filter(employee=me, status__in=("pending", "approved"), start_date__lte=end_date, end_date__gte=start_date).exists():
        _err("Cette période chevauche une autre demande.", "overlap")
    if ltype.requires_balance and available(me.id, ltype.id) < days:
        _err("Solde disponible insuffisant (les demandes en attente sont réservées).", "insufficient_balance")
    req = LeaveRequest.objects.create(employee=me, leave_type=ltype, start_date=start_date, end_date=end_date, days=days,
                                      reason=reason, created_by=actor)
    req.workflow_instance = workflows.start(code=WORKFLOW_CODE, target_type="leave_request", target_id=req.id, requester=actor,
                                            context={"days": str(days)})
    req.save(update_fields=["workflow_instance"])
    events.publish("leave_request.created", aggregate_type="leave_request", aggregate_id=req.id,
                   changes={"leave_type": ltype.code, "start_date": str(start_date), "end_date": str(end_date), "days": str(days)})
    return req


@transaction.atomic
def cancel_request(req: LeaveRequest, *, actor) -> LeaveRequest:
    req = LeaveRequest.objects.select_for_update().select_related("leave_type").get(pk=req.pk)
    if req.created_by_id != actor.id:
        _err("Seul le demandeur peut annuler sa demande.", "not_requester")
    if req.status == "pending":
        workflows.cancel(req.workflow_instance, actor=actor)  # le gestionnaire passe la demande à « cancelled »
    elif req.status == "approved" and req.start_date > date.today():
        req.status = "cancelled"
        req.save(update_fields=["status"])
        if req.leave_type.requires_balance:
            _entry(employee=req.employee, ltype=req.leave_type, days=req.days, kind="reversal", actor=actor, request=req, reason="Annulation")
        events.publish("leave_request.cancelled", aggregate_type="leave_request", aggregate_id=req.id)
    else:
        _err("Cette demande ne peut plus être annulée.", "not_cancellable")
    req.refresh_from_db()
    return req


# ------------------------------------------------------------------------------------------ Gestionnaires du moteur
# Exécutés DANS la transaction de la décision : un échec annule la décision.

def _request_of(instance) -> LeaveRequest:
    return LeaveRequest.objects.select_for_update().select_related("leave_type").get(pk=instance.target_id)


def on_approved(instance) -> None:
    req = _request_of(instance)
    req.status = "approved"
    req.save(update_fields=["status"])
    if req.leave_type.requires_balance:
        _entry(employee=req.employee, ltype=req.leave_type, days=-req.days, kind="debit", request=req, reason="Congé approuvé")
    events.publish("leave_request.approved", aggregate_type="leave_request", aggregate_id=req.id)


def on_rejected(instance) -> None:
    req = _request_of(instance)
    req.status = "rejected"
    req.save(update_fields=["status"])
    events.publish("leave_request.rejected", aggregate_type="leave_request", aggregate_id=req.id)


def on_cancelled(instance) -> None:
    req = _request_of(instance)
    req.status = "cancelled"
    req.save(update_fields=["status"])
    events.publish("leave_request.cancelled", aggregate_type="leave_request", aggregate_id=req.id)


def describe(instance) -> dict:
    """Résumé montré à l'approbateur : qui, quel type, quelles dates, combien de jours. Jamais le motif (peut être médical)."""
    req = LeaveRequest.objects.select_related("employee", "leave_type").get(pk=instance.target_id)
    return {"employee": f"{req.employee.last_name} {req.employee.first_name}".strip(), "leave_type": req.leave_type.label,
            "start_date": req.start_date.isoformat(), "end_date": req.end_date.isoformat(), "days": str(req.days)}
