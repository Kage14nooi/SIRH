"""Écritures employés : cycle de vie, affectations datées, données sensibles chiffrées.

Les valeurs sensibles ne sont JAMAIS écrites dans l'outbox ni dans l'audit : seulement les NOMS des champs changés."""
from datetime import date, timedelta

from django.db import IntegrityError, transaction

from apps.accounts.models import Membership
from apps.core import crypto, events, hooks
from apps.core.exceptions import DomainError
from apps.core.tenant_context import require_tenant_id
from apps.organization.models import Department, JobPosition
from apps.tenants.models import Establishment

from .models import Assignment, Employee, EmployeeSensitive

PROFILE_FIELDS = ("first_name", "last_name", "birth_date", "nationality_country_code", "work_email", "phone",
                  "address_line", "postal_code", "city", "country_code")
TRANSITIONS = {"candidate": {"hired"}, "hired": {"active", "exited"}, "active": {"suspended", "exited"},
               "suspended": {"active", "exited"}, "exited": set()}


def _lock(employee: Employee) -> Employee:
    return Employee.objects.select_for_update().get(pk=employee.pk)


def _check_version(employee: Employee, expected_version):
    if expected_version is not None and expected_version != employee.version:
        raise DomainError("Le dossier a été modifié entre-temps : rechargez-le.", code="employees.version_conflict")


@transaction.atomic
def create_employee(*, matricule: str, first_name: str, last_name: str, **profile) -> Employee:
    require_tenant_id()
    employee = Employee(matricule=matricule, first_name=first_name, last_name=last_name,
                        **{k: v for k, v in profile.items() if k in PROFILE_FIELDS})
    employee.full_clean(exclude=["company", "user"], validate_unique=False)
    try:
        with transaction.atomic():
            employee.save()
    except IntegrityError:
        raise DomainError("Ce matricule existe déjà.", code="employees.matricule_taken")
    events.publish("employee.created", aggregate_type="employee", aggregate_id=employee.id, changes={"matricule": matricule})
    return employee


@transaction.atomic
def update_employee(employee: Employee, *, expected_version=None, **fields) -> Employee:
    employee = _lock(employee)
    _check_version(employee, expected_version)
    changed = []
    for name, value in fields.items():
        if name in PROFILE_FIELDS and getattr(employee, name) != value:
            setattr(employee, name, value)
            changed.append(name)
    if changed:
        employee.full_clean(exclude=["company", "user"], validate_unique=False)
        employee.version += 1
        employee.save()
        events.publish("employee.updated", aggregate_type="employee", aggregate_id=employee.id, changes={"fields": changed})
    return employee


def _transition(employee: Employee, target: str) -> Employee:
    if target not in TRANSITIONS[employee.status]:
        raise DomainError(f"Transition impossible : {employee.status} -> {target}.", code="employees.invalid_transition")
    return employee


@transaction.atomic
def hire(employee: Employee, *, hire_date: date) -> Employee:
    employee = _transition(_lock(employee), "hired")
    employee.status, employee.hire_date = "hired", hire_date
    employee.version += 1
    employee.save()
    events.publish("employee.hired", aggregate_type="employee", aggregate_id=employee.id, changes={"hire_date": hire_date.isoformat()})
    return employee


@transaction.atomic
def activate(employee: Employee) -> Employee:
    """hired -> active (prise de poste) ou suspended -> active (reprise)."""
    employee = _transition(_lock(employee), "active")
    employee.status = "active"
    employee.version += 1
    employee.save()
    events.publish("employee.activated", aggregate_type="employee", aggregate_id=employee.id)
    return employee


@transaction.atomic
def suspend(employee: Employee) -> Employee:
    employee = _transition(_lock(employee), "suspended")
    employee.status = "suspended"
    employee.version += 1
    employee.save()
    events.publish("employee.suspended", aggregate_type="employee", aggregate_id=employee.id)
    return employee


@transaction.atomic
def exit_employee(employee: Employee, *, exit_date: date, reason: str = "") -> Employee:
    """Sortie : date obligatoire, jamais antérieure à l'embauche ; l'affectation ouverte est close à cette date."""
    employee = _transition(_lock(employee), "exited")
    if employee.hire_date and exit_date < employee.hire_date:
        raise DomainError("La date de sortie précède la date d'embauche.", code="employees.exit_before_hire")
    open_assignment = Assignment.objects.select_for_update().filter(employee=employee, valid_to__isnull=True).first()
    if open_assignment is not None:
        if exit_date < open_assignment.valid_from:
            raise DomainError("La date de sortie précède le début de l'affectation en cours.", code="employees.exit_before_assignment")
        open_assignment.valid_to = exit_date
        open_assignment.save(update_fields=["valid_to"])
    employee.status, employee.exit_date, employee.exit_reason = "exited", exit_date, reason or None
    employee.version += 1
    employee.save()
    events.publish("employee.exited", aggregate_type="employee", aggregate_id=employee.id, changes={"exit_date": exit_date.isoformat()})
    hooks.run("employee.exited", employee=employee, exit_date=exit_date, reason=reason)  # ex. contracts : rupture des contrats ouverts
    return employee


@transaction.atomic
def link_user(employee: Employee, *, user) -> Employee:
    """Rattache un compte self-service : le compte doit avoir un accès ACTIF dans cette entreprise."""
    employee = _lock(employee)
    company_id = require_tenant_id()
    if not Membership.unscoped.filter(company_id=company_id, user=user, status="active").exists():
        raise DomainError("Ce compte n'a pas d'accès actif dans l'entreprise.", code="employees.user_without_access")
    if Employee.objects.filter(user=user).exclude(pk=employee.pk).exists():
        raise DomainError("Ce compte est déjà rattaché à un autre dossier.", code="employees.user_already_linked")
    employee.user = user
    employee.version += 1
    employee.save()
    events.publish("employee.user_linked", aggregate_type="employee", aggregate_id=employee.id)
    return employee


def _get(model, public_id, code):
    try:
        return model.objects.get(public_id=public_id)
    except model.DoesNotExist:
        raise DomainError("Élément introuvable.", code=code)


def _creates_management_loop(employee_id: int, manager_id: int) -> bool:
    """Vrai si `manager_id` dépend (directement ou non) de `employee_id` : le nommer manager fermerait une boucle."""
    seen, current = set(), manager_id
    while current is not None and current not in seen:
        if current == employee_id:
            return True
        seen.add(current)
        current = (Assignment.objects.filter(employee_id=current, valid_to__isnull=True).values_list("manager_id", flat=True).first())
    return False


@transaction.atomic
def assign(employee: Employee, *, establishment_public_id, department_public_id, position_public_id,
           manager_public_id=None, valid_from: date) -> Assignment:
    """Nouvelle affectation à partir de `valid_from` ; l'ancienne est close la veille. L'historique n'est jamais modifié."""
    employee = _lock(employee)
    if employee.status in ("candidate", "exited"):
        raise DomainError("Affectation impossible pour ce statut.", code="employees.assign_invalid_status")
    establishment = _get(Establishment, establishment_public_id, "employees.establishment_not_found")
    department = _get(Department, department_public_id, "employees.department_not_found")
    position = _get(JobPosition, position_public_id, "employees.position_not_found")
    if not department.is_active or not position.is_active:
        raise DomainError("Département ou poste désactivé.", code="employees.inactive_reference")
    if department.establishment_id not in (None, establishment.id):
        raise DomainError("Ce département appartient à un autre établissement.", code="employees.department_establishment_mismatch")
    manager = None
    if manager_public_id is not None:
        manager = _get(Employee, manager_public_id, "employees.manager_not_found")
        if manager.id == employee.id:
            raise DomainError("Un employé ne peut pas être son propre responsable.", code="employees.manager_self")
        if manager.status == "exited":
            raise DomainError("Le responsable a quitté l'entreprise.", code="employees.manager_exited")
        if _creates_management_loop(employee.id, manager.id):
            raise DomainError("Ce responsable dépend déjà de cet employé.", code="employees.manager_loop")
    if employee.hire_date and valid_from < employee.hire_date:
        raise DomainError("L'affectation précède la date d'embauche.", code="employees.assign_before_hire")
    current = Assignment.objects.select_for_update().filter(employee=employee, valid_to__isnull=True).first()
    if current is not None:
        if valid_from <= current.valid_from:
            raise DomainError("La nouvelle affectation doit commencer après celle en cours.", code="employees.assign_not_after_current")
        current.valid_to = valid_from - timedelta(days=1)
        current.save(update_fields=["valid_to"])
    assignment = Assignment(employee=employee, establishment=establishment, department=department, position=position,
                            manager=manager, valid_from=valid_from)
    assignment.save()
    events.publish("employee.assigned", aggregate_type="employee", aggregate_id=employee.id,
                   changes={"establishment_id": establishment.id, "department_id": department.id, "position_id": position.id,
                            "manager_id": getattr(manager, "id", None), "valid_from": valid_from.isoformat()})
    return assignment


def _last4(value: str) -> str:
    return "".join(value.split())[-4:]


@transaction.atomic
def set_sensitive(employee: Employee, *, national_id=..., iban=...) -> EmployeeSensitive:
    """Saisit/efface les données sensibles. `...` = inchangé, `None` ou `""` = effacer. Chiffrées au repos ;
    l'empreinte aveugle interdit le même numéro d'identité sur deux dossiers de l'entreprise."""
    employee = _lock(employee)
    record, _ = EmployeeSensitive.objects.get_or_create(employee=employee)
    changed = []
    if national_id is not ...:
        if national_id:
            digest = crypto.blind_index(national_id)
            if EmployeeSensitive.objects.filter(national_id_hash=digest).exclude(pk=record.pk).exists():
                raise DomainError("Ce numéro d'identité est déjà utilisé.", code="employees.national_id_taken")
            record.national_id_enc, record.national_id_hash, record.national_id_last4 = crypto.encrypt(national_id), digest, _last4(national_id)
        else:
            record.national_id_enc = record.national_id_hash = record.national_id_last4 = None
        changed.append("national_id")
    if iban is not ...:
        if iban:
            record.iban_enc, record.iban_last4 = crypto.encrypt(iban), _last4(iban)
        else:
            record.iban_enc = record.iban_last4 = None
        changed.append("iban")
    if changed:
        record.save()
        events.publish("employee.sensitive_updated", aggregate_type="employee", aggregate_id=employee.id, changes={"fields": changed})
    return record
