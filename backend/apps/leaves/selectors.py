from decimal import Decimal

from django.db.models import Sum

from apps.employees import selectors as emp
from apps.employees.models import Employee

from . import permissions
from .models import LeaveLedgerEntry, LeaveRequest, LeaveType


def list_types():
    return LeaveType.objects.order_by("code")


def get_type(public_id) -> LeaveType:
    return LeaveType.objects.get(public_id=public_id)


def _visible_employee_ids(user, code):
    return Employee.objects.filter(emp.scope_filter(user, code))


def visible_requests(user):
    """Demandes des employés visibles par `user` : filtré dans le SQL, hors périmètre = absent."""
    return (LeaveRequest.objects.select_related("employee", "leave_type")
            .filter(employee__in=_visible_employee_ids(user, permissions.REQUEST_READ)).order_by("-start_date", "id"))


def get_own_request(user, public_id) -> LeaveRequest:
    return LeaveRequest.objects.select_related("employee", "leave_type").get(public_id=public_id, created_by=user)


def balances(user, employee_public_id=None) -> list[dict]:
    """Solde, jours en attente et disponible par (employé visible, type avec décompte)."""
    employees = _visible_employee_ids(user, permissions.BALANCE_READ)
    if employee_public_id:
        employees = employees.filter(public_id=employee_public_id)
    return _balances_of(list(employees.values_list("id", flat=True)))


def _balances_of(ids: list[int]) -> list[dict]:
    sums = {(r["employee_id"], r["leave_type_id"]): r["s"] for r in
            LeaveLedgerEntry.objects.filter(employee_id__in=ids).values("employee_id", "leave_type_id").annotate(s=Sum("days"))}
    held = {(r["employee_id"], r["leave_type_id"]): r["s"] for r in
            LeaveRequest.objects.filter(employee_id__in=ids, status="pending").values("employee_id", "leave_type_id").annotate(s=Sum("days"))}
    types = list(LeaveType.objects.filter(requires_balance=True).order_by("code"))
    out = []
    for e in Employee.objects.filter(id__in=ids).order_by("matricule"):
        for t in types:
            bal, pend = sums.get((e.id, t.id), Decimal("0")), held.get((e.id, t.id), Decimal("0"))
            if bal or pend or t.is_active:
                out.append({"employee": e.public_id, "leave_type": t.public_id, "leave_type_code": t.code,
                            "balance": bal, "pending": pend, "available": bal - pend})
    return out


# ------------------------------------------------------------------------------------------ « Les miens » (self-service)
# Pas de périmètre à interpréter : uniquement les données de l'employé lié au compte. Droit requis : `request.create`.

def my_requests(user):
    return LeaveRequest.objects.select_related("employee", "leave_type").filter(created_by=user).order_by("-start_date", "id")


def my_balances(user) -> list[dict]:
    me = Employee.objects.filter(user=user).first()
    return _balances_of([me.id]) if me else []
