import uuid

from django.conf import settings

from .net import client_ip
from .request_context import RequestInfo, permission_cache, reset_request_info, set_request_info


class RequestContextMiddleware:
    """Pose request_id et IP ; l'acteur est ajouté une fois l'utilisateur résolu."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        request_id = str(uuid.uuid4())
        request.request_id = request_id
        # IP réelle : voir core/net.py (jamais l'en-tête brut, falsifiable par le client).
        token = set_request_info(
            RequestInfo(request_id=request_id, ip_address=client_ip(request.META, settings.TRUSTED_PROXY_HOPS))
        )
        cache_token = permission_cache.set({})  # un cache de permissions par requête
        try:
            response = self.get_response(request)
        finally:
            permission_cache.reset(cache_token)
            reset_request_info(token)
        response["X-Request-Id"] = request_id
        return response
