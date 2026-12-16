import django_filters
from django.db.models import Q

from .models import Assignment, Employee


def _open(**kw):
    return Assignment.objects.filter(valid_to__isnull=True, **kw).values("employee_id")


class EmployeeFilter(django_filters.FilterSet):
    """Filtres explicites (le TenantManager interdit la résolution des champs à l'import)."""

    status = django_filters.CharFilter(field_name="status")
    search = django_filters.CharFilter(method="filter_search", label="Matricule, nom ou courriel")
    establishment = django_filters.UUIDFilter(method="filter_establishment")
    department = django_filters.UUIDFilter(method="filter_department")
    manager = django_filters.UUIDFilter(method="filter_manager")

    class Meta:
        model = Employee
        fields: list[str] = []

    def filter_search(self, qs, name, value):
        return qs.filter(Q(matricule__icontains=value) | Q(first_name__icontains=value) | Q(last_name__icontains=value)
                         | Q(work_email__icontains=value))

    def filter_establishment(self, qs, name, value):
        return qs.filter(pk__in=_open(establishment__public_id=value))

    def filter_department(self, qs, name, value):
        return qs.filter(pk__in=_open(department__public_id=value))

    def filter_manager(self, qs, name, value):
        return qs.filter(pk__in=_open(manager__public_id=value))
