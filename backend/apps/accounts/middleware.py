import dataclasses

from django.http import JsonResponse

from apps.core.request_context import get_request_info, reset_request_info, set_request_info
from apps.core.tenant_context import reset_tenant, set_tenant

from . import selectors

TENANT_HEADER = "X-Company-Id"


class TenantMiddleware:
    """Résout le tenant : utilisateur authentifié + `X-Company-Id` (UUID public) + accès ACTIF.

    L'accès est revérifié à chaque requête : une révocation est immédiate. Un en-tête présent
    mais invalide/non autorisé => 403 (jamais de repli silencieux sur un autre tenant).
    Sans en-tête : aucun tenant, et le TenantManager échoue en mode fermé.
    """

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        tenant_token = info_token = None
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated:
            info_token = set_request_info(dataclasses.replace(get_request_info(), user_id=user.id))
            header = request.headers.get(TENANT_HEADER)
            if header:
                company = selectors.get_user_company(user, header)
                if company is None:
                    reset_request_info(info_token)
                    return JsonResponse(
                        {"code": "tenant.forbidden", "message": "Accès à cette entreprise refusé.",
                         "details": None, "request_id": getattr(request, "request_id", None)},
                        status=403,
                    )
                tenant_token = set_tenant(company.id)
        try:
            return self.get_response(request)
        finally:
            if tenant_token is not None:
                reset_tenant(tenant_token)
            if info_token is not None:
                reset_request_info(info_token)
