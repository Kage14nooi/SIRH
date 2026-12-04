from rest_framework.generics import ListAPIView

from apps.accounts.permissions import AUDIT_READ

from . import selectors
from .filters import AuditLogFilter
from .serializers import AuditLogSerializer


class AuditLogListView(ListAPIView):
    """Journal d'audit de l'entreprise active (lecture seule, plus récent d'abord)."""

    serializer_class = AuditLogSerializer
    filterset_class = AuditLogFilter
    required_permission = AUDIT_READ

    def get_queryset(self):
        return selectors.list_audit_for_current_tenant()
