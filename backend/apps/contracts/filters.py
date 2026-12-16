import django_filters

from .models import Contract


class ContractFilter(django_filters.FilterSet):
    status = django_filters.CharFilter(field_name="status")
    employee = django_filters.UUIDFilter(field_name="employee__public_id")
    contract_type = django_filters.UUIDFilter(field_name="contract_type__public_id")
    active_on = django_filters.DateFilter(method="filter_active_on", label="En vigueur à cette date")

    class Meta:
        model = Contract
        fields: list[str] = []

    def filter_active_on(self, qs, name, value):
        from django.db.models import Q

        return qs.filter(status__in=["active", "suspended", "terminated"], start_date__lte=value).filter(Q(end_date__isnull=True) | Q(end_date__gte=value))
