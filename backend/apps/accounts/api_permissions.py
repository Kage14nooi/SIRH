from django.conf import settings
from rest_framework.permissions import SAFE_METHODS, BasePermission

from apps.core import permission_registry
from apps.core.tenant_context import require_tenant_id

from . import permission_service, selectors


class RequirePermission(BasePermission):
    """Permission DRF par défaut : refus si la vue ne déclare pas `required_permission`.

    `required_permission` : un code, ou un dict {méthode HTTP: code}. Une méthode absente du
    dict est refusée. Une vue publique ou « connecté seulement » doit surcharger
    `permission_classes` explicitement (AllowAny / IsAuthenticated).

    Politique 2FA : si ENFORCE_2FA_FOR_SENSITIVE est actif, une permission SENSIBLE (paie, gestion des accès, audit…)
    n'est utilisable qu'avec la double authentification activée. Le contrôle vient APRÈS la permission : on ne révèle
    rien à un utilisateur qui ne détient pas le droit.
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
        if not permission_service.has_permission(request.user, company_id, required):
            # Lecture à périmètre : un accès limité (établissement, département, subordonnés, soi-même) suffit pour
            # ENTRER ; c'est le selector de la vue qui restreint les lignes visibles. Jamais pour une écriture.
            if not (
                getattr(view, "scoped_read", False)
                and request.method in SAFE_METHODS
                and selectors.membership_scopes(request.user, company_id, required)
            ):
                return False
        if (
            settings.ENFORCE_2FA_FOR_SENSITIVE
            and required in permission_registry.sensitive_codes()
            and not request.user.totp_enabled
        ):
            from apps.core.exceptions import TwoFactorRequired  # import différé : DRF charge ce module pendant son propre import

            raise TwoFactorRequired()
        return True
