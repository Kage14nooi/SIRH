from apps.core.tenant_context import require_tenant_id

from .models import AuditLog


def list_audit_for_current_tenant():
    """AuditLog n'est pas un TenantModel : le scope tenant est appliqué ici, explicitement."""
    return AuditLog.objects.filter(company_id=require_tenant_id()).order_by("-occurred_at", "-id")
