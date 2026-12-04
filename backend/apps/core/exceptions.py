"""Erreurs métier et handler DRF unique : {code, message, details, request_id}."""
from rest_framework import status
from rest_framework.exceptions import APIException, ValidationError
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler

from .request_context import get_request_info
from .tenant_context import TenantNotSet


class DomainError(APIException):
    status_code = status.HTTP_400_BAD_REQUEST
    default_code = "domain.error"
    default_detail = "Opération refusée."


class InvalidCredentials(DomainError):
    status_code = status.HTTP_401_UNAUTHORIZED
    default_code = "auth.invalid_credentials"
    default_detail = "Identifiants invalides."


class AccountLocked(DomainError):
    status_code = status.HTTP_403_FORBIDDEN
    default_code = "auth.account_locked"
    default_detail = "Compte temporairement verrouillé."


def api_exception_handler(exc, context):
    if isinstance(exc, TenantNotSet):
        body = {"code": "tenant.required", "message": "Entreprise active non précisée.", "details": None}
        response = Response(body, status=status.HTTP_400_BAD_REQUEST)
    else:
        response = drf_exception_handler(exc, context)
        if response is None:
            return None
        if isinstance(exc, ValidationError):
            code, message, details = "validation.error", "Données invalides.", response.data
        else:
            code = getattr(exc, "default_code", "error")
            codes = exc.get_codes() if hasattr(exc, "get_codes") else None
            if isinstance(codes, str):  # code explicite passé à l'exception : DomainError("...", code="x")
                code = codes
            message, details = str(getattr(exc, "detail", "Erreur.")), getattr(exc, "summary", None)
        response.data = {"code": code, "message": message, "details": details}
    response.data["request_id"] = get_request_info().request_id
    return response


class TwoFactorRequired(DomainError):
    """L'utilisateur détient une permission SENSIBLE mais n'a pas activé la 2FA (politique ENFORCE_2FA_FOR_SENSITIVE)."""

    status_code = status.HTTP_403_FORBIDDEN
    default_code = "auth.2fa_required"
    default_detail = "Cette action exige la double authentification : activez-la dans vos paramètres de sécurité."
