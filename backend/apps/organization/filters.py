import django_filters
from django.db.models import Q

from .models import Department, JobPosition


class DepartmentFilter(django_filters.FilterSet):
    """Filtres explicites (voir tenants.filters : le TenantManager interdit la résolution à l'import)."""

    is_active = django_filters.BooleanFilter(field_name="is_active")
    establishment = django_filters.UUIDFilter(field_name="establishment__public_id")
    parent = django_filters.UUIDFilter(field_name="parent__public_id")
    search = django_filters.CharFilter(method="filter_search")

    class Meta:
        model = Department
        fields: list[str] = []

    def filter_search(self, queryset, name, value):
        return queryset.filter(Q(code__icontains=value) | Q(name__icontains=value))


class PositionFilter(django_filters.FilterSet):
    is_active = django_filters.BooleanFilter(field_name="is_active")
    search = django_filters.CharFilter(method="filter_search")

    class Meta:
        model = JobPosition
        fields: list[str] = []

    def filter_search(self, queryset, name, value):
        return queryset.filter(Q(code__icontains=value) | Q(title__icontains=value))
