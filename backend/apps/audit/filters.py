import django_filters

from .models import AuditLog


class AuditLogFilter(django_filters.FilterSet):
    action = django_filters.CharFilter(field_name="action")
    object_type = django_filters.CharFilter(field_name="object_type")
    user_id = django_filters.NumberFilter(field_name="user_id")
    date_from = django_filters.IsoDateTimeFilter(field_name="occurred_at", lookup_expr="gte")
    date_to = django_filters.IsoDateTimeFilter(field_name="occurred_at", lookup_expr="lte")

    class Meta:
        model = AuditLog
        fields: list[str] = []
