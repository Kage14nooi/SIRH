"""Lectures employés, filtrées par PÉRIMÈTRE dans le SQL (jamais après coup).

Périmètres d'un accès (Membership.scope_type) : company = tous ; establishment = affectation ouverte dans cet
établissement ; department = affectation ouverte dans ce département ou ses descendants ; subordinates = sa ligne
hiérarchique (directs et indirects, plus soi-même) ; self = son propre dossier."""
from django.db.models import Q

from apps.accounts import selectors as access
from apps.core.tenant_context import require_tenant_id
from apps.organization import selectors as org

from . import permissions
from .models import Assignment, Employee


def own_employee(user):
    return Employee.objects.filter(user=user).first()


def report_ids(manager_id: int) -> set[int]:
    """Subordonnés directs et indirects (affectations OUVERTES), avec protection contre les boucles de données."""
    found, frontier = set(), {manager_id}
    while frontier:
        frontier = set(Assignment.objects.filter(valid_to__isnull=True, manager_id__in=frontier)
                       .values_list("employee_id", flat=True)) - found - {manager_id}
        found |= frontier
    return found


def _open(**kw):
    return Assignment.objects.filter(valid_to__isnull=True, **kw).values("employee_id")


def scope_filter(user, permission_code=permissions.EMPLOYEE_READ) -> Q:
    """Condition SQL des employés visibles par `user` pour `permission_code`. Vide si aucun accès."""
    company_id = require_tenant_id()
    visible = Q(pk__in=[])
    for scope_type, establishment_id, department_id in access.membership_scopes(user, company_id, permission_code):
        if scope_type == "company":
            return Q()
        if scope_type == "establishment":
            visible |= Q(pk__in=_open(establishment_id=establishment_id))
        elif scope_type == "department":
            visible |= Q(pk__in=_open(department_id__in=org.descendant_ids(department_id)))
        elif scope_type == "subordinates":
            me = own_employee(user)
            if me is not None:
                visible |= Q(pk__in=report_ids(me.id) | {me.id})
        elif scope_type == "self":
            me = own_employee(user)
            if me is not None:
                visible |= Q(pk=me.id)
    return visible


def visible_employees(user):
    return Employee.objects.filter(scope_filter(user)).order_by("last_name", "first_name", "id")


def get_visible_employee(user, public_id) -> Employee:
    """404 (DoesNotExist) si l'employé est absent, d'un autre tenant OU hors du périmètre de `user`."""
    return Employee.objects.filter(scope_filter(user)).get(public_id=public_id)


def get_employee(public_id) -> Employee:
    return Employee.objects.get(public_id=public_id)


def current_assignment(employee_id: int):
    return (Assignment.objects.select_related("establishment", "department", "position", "manager")
            .filter(employee_id=employee_id, valid_to__isnull=True).first())


def current_assignments(employee_ids):
    """Affectations ouvertes de plusieurs employés en UNE requête (évite le N+1 des listes)."""
    rows = (Assignment.objects.select_related("establishment", "department", "position", "manager")
            .filter(employee_id__in=list(employee_ids), valid_to__isnull=True))
    return {a.employee_id: a for a in rows}


def assignment_history(employee_id: int):
    return (Assignment.objects.select_related("establishment", "department", "position", "manager")
            .filter(employee_id=employee_id).order_by("-valid_from"))
