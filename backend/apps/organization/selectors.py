"""Lectures de l'organisation, toujours scopées par le tenant courant."""
from .models import Department, JobPosition


def list_departments():
    return Department.objects.select_related("establishment", "parent").order_by("code")


def get_department(public_id) -> Department:
    return Department.objects.select_related("establishment", "parent").get(public_id=public_id)


def descendant_ids(department_id: int) -> set[int]:
    """Identifiants du département et de tous ses descendants (parcours en largeur, une requête par niveau)."""
    found, frontier = {department_id}, {department_id}
    while frontier:
        frontier = set(Department.objects.filter(parent_id__in=frontier).values_list("id", flat=True)) - found
        found |= frontier
    return found


def list_positions():
    return JobPosition.objects.order_by("code")


def get_position(public_id) -> JobPosition:
    return JobPosition.objects.get(public_id=public_id)
