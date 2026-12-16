from apps.employees import selectors as emp
from apps.employees.models import Employee

from . import permissions
from .models import Contract, ContractSalary, ContractType


def list_types():
    return ContractType.objects.order_by("code")


def get_type(public_id) -> ContractType:
    return ContractType.objects.get(public_id=public_id)


def _base():
    return Contract.objects.select_related("employee", "establishment", "position", "contract_type")


def visible_contracts(user, permission_code=permissions.CONTRACT_READ):
    """Un contrat est visible si son employé l'est : même périmètre, filtré dans le SQL."""
    return _base().filter(employee__in=Employee.objects.filter(emp.scope_filter(user, permission_code))).order_by("-start_date", "id")


def get_visible_contract(user, public_id, permission_code=permissions.CONTRACT_READ) -> Contract:
    return visible_contracts(user, permission_code).get(public_id=public_id)


def get_contract(public_id) -> Contract:
    return _base().get(public_id=public_id)


def salaries(contract_id: int):
    return ContractSalary.objects.filter(contract_id=contract_id).order_by("-valid_from")


def current_salary(contract_id: int):
    return ContractSalary.objects.filter(contract_id=contract_id, valid_to__isnull=True).first()
