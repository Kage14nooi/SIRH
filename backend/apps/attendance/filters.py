"""Filtres EXPLICITES (jamais `Meta.fields` : il interrogerait le manager au chargement, interdit hors tenant)."""
import django_filters

from .models import AttendanceAnomaly, AttendanceCorrection, AttendanceEvent, DailyAttendance


class EventFilter(django_filters.FilterSet):
    employee_ref = django_filters.NumberFilter(field_name="employee_ref")
    device = django_filters.UUIDFilter(field_name="device__public_id")
    source = django_filters.CharFilter(field_name="source")
    date_from = django_filters.IsoDateTimeFilter(field_name="occurred_at", lookup_expr="gte")
    date_to = django_filters.IsoDateTimeFilter(field_name="occurred_at", lookup_expr="lte")
    include_voided = django_filters.BooleanFilter(method="filter_voided", label="Inclure les pointages annulés")

    class Meta:
        model = AttendanceEvent
        fields: list[str] = []

    def filter_voided(self, queryset, name, value):
        return queryset if value else queryset.filter(voided_correction__isnull=True)

    @property
    def qs(self):
        queryset = super().qs
        if "include_voided" not in self.data:  # par défaut, les pointages annulés sont masqués
            queryset = queryset.filter(voided_correction__isnull=True)
        return queryset


class PresenceFilter(django_filters.FilterSet):
    employee_ref = django_filters.NumberFilter(field_name="employee_ref")
    date_from = django_filters.DateFilter(field_name="work_date", lookup_expr="gte")
    date_to = django_filters.DateFilter(field_name="work_date", lookup_expr="lte")
    is_complete = django_filters.BooleanFilter(field_name="is_complete")

    class Meta:
        model = DailyAttendance
        fields: list[str] = []


class AnomalyFilter(django_filters.FilterSet):
    status = django_filters.CharFilter(field_name="status")
    kind = django_filters.CharFilter(field_name="kind")
    employee_ref = django_filters.NumberFilter(field_name="employee_ref")
    device = django_filters.UUIDFilter(field_name="device__public_id")

    class Meta:
        model = AttendanceAnomaly
        fields: list[str] = []


class CorrectionFilter(django_filters.FilterSet):
    status = django_filters.CharFilter(field_name="status")
    employee_ref = django_filters.NumberFilter(field_name="employee_ref")

    class Meta:
        model = AttendanceCorrection
        fields: list[str] = []
