"""Écritures de l'organisation. Règles : code unique par entreprise, arbre sans cycle, établissement du tenant."""
from django.db import IntegrityError, transaction

from apps.core import events
from apps.core.exceptions import DomainError
from apps.core.tenant_context import require_tenant_id
from apps.tenants.models import Establishment

from . import selectors
from .models import Department, JobPosition


def _establishment(public_id):
    if public_id is None:
        return None
    try:
        return Establishment.objects.get(public_id=public_id)
    except Establishment.DoesNotExist:
        raise DomainError("Établissement introuvable.", code="organization.establishment_not_found")


def _parent(public_id):
    if public_id is None:
        return None
    try:
        return Department.objects.get(public_id=public_id)
    except Department.DoesNotExist:
        raise DomainError("Département parent introuvable.", code="organization.parent_not_found")


@transaction.atomic
def create_department(*, code: str, name: str, establishment_public_id=None, parent_public_id=None) -> Department:
    require_tenant_id()
    parent = _parent(parent_public_id)
    if parent is not None and not parent.is_active:
        raise DomainError("Le département parent est désactivé.", code="organization.parent_inactive")
    department = Department(code=code, name=name, establishment=_establishment(establishment_public_id), parent=parent)
    department.full_clean(exclude=["company"], validate_unique=False)
    try:
        with transaction.atomic():
            department.save()
    except IntegrityError:
        raise DomainError("Ce code de département existe déjà.", code="organization.code_taken")
    events.publish("department.created", aggregate_type="department", aggregate_id=department.id,
                   changes={"code": code, "name": name})
    return department


@transaction.atomic
def update_department(department: Department, *, name=None, establishment_public_id=..., parent_public_id=...) -> Department:
    """Renomme, rattache à un établissement, ou DÉPLACE dans l'arbre (`parent_public_id=None` = racine). `...` = inchangé."""
    changes = {}
    if name is not None and name != department.name:
        changes["name"] = [department.name, name]
        department.name = name
    if establishment_public_id is not ...:
        establishment = _establishment(establishment_public_id)
        if getattr(establishment, "id", None) != department.establishment_id:
            changes["establishment_id"] = [department.establishment_id, getattr(establishment, "id", None)]
            department.establishment = establishment
    if parent_public_id is not ...:
        parent = _parent(parent_public_id)
        if getattr(parent, "id", None) != department.parent_id:
            if parent is not None and parent.id in selectors.descendant_ids(department.id):
                raise DomainError("Un département ne peut pas être placé sous lui-même ni sous un de ses descendants.",
                                  code="organization.cycle")
            if parent is not None and not parent.is_active:
                raise DomainError("Le département parent est désactivé.", code="organization.parent_inactive")
            changes["parent_id"] = [department.parent_id, getattr(parent, "id", None)]
            department.parent = parent
    if changes:
        department.version += 1
        department.save()
        events.publish("department.updated", aggregate_type="department", aggregate_id=department.id, changes=changes)
    return department


@transaction.atomic
def set_department_active(department: Department, active: bool) -> Department:
    if department.is_active == active:
        return department
    if not active and department.children.filter(is_active=True).exists():
        raise DomainError("Désactivez d'abord les sous-départements actifs.", code="organization.has_active_children")
    if active and department.parent is not None and not department.parent.is_active:
        raise DomainError("Le département parent est désactivé.", code="organization.parent_inactive")
    department.is_active = active
    department.version += 1
    department.save()
    events.publish("department.activated" if active else "department.deactivated", aggregate_type="department",
                   aggregate_id=department.id)
    return department


@transaction.atomic
def create_position(*, code: str, title: str) -> JobPosition:
    require_tenant_id()
    position = JobPosition(code=code, title=title)
    position.full_clean(exclude=["company"], validate_unique=False)
    try:
        with transaction.atomic():
            position.save()
    except IntegrityError:
        raise DomainError("Ce code de poste existe déjà.", code="organization.code_taken")
    events.publish("position.created", aggregate_type="job_position", aggregate_id=position.id, changes={"code": code})
    return position


@transaction.atomic
def update_position(position: JobPosition, *, title=None, is_active=None) -> JobPosition:
    changes = {}
    if title is not None and title != position.title:
        changes["title"] = [position.title, title]
        position.title = title
    if is_active is not None and is_active != position.is_active:
        changes["is_active"] = [position.is_active, is_active]
        position.is_active = is_active
    if changes:
        position.version += 1
        position.save()
        events.publish("position.updated", aggregate_type="job_position", aggregate_id=position.id, changes=changes)
    return position
