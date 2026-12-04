from rest_framework.permissions import BasePermission

from apps.core.tenant_context import require_tenant_id

from . import permission_service


class RequirePermission(BasePermission):
    """Permission DRF par défaut : refus si la vue ne déclare pas `required_permission`.

    `required_permission` : un code, ou un dict {méthode HTTP: code}. Une méthode absente du
    dict est refusée. Une vue publique ou « connecté seulement » doit surcharger
    `permission_classes` explicitement (AllowAny / IsAuthenticated).
    """

    message = "Permission insuffisante."

    def has_permission(self, request, view):
        if not (request.user and request.user.is_authenticated):
            return False
        required = getattr(view, "required_permission", None)
        if isinstance(required, dict):
            required = required.get(request.method)
        if required is None:
            return False
        company_id = require_tenant_id()  # sans tenant : 400 tenant.required
        return permission_service.has_permission(request.user, company_id, required)
