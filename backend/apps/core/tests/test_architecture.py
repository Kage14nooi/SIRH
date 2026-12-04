"""Tests d'architecture (CI) : isolation tenant et permissions déclarées."""
from django.apps import apps
from django.urls import URLPattern, URLResolver, get_resolver
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.views import APIView

from apps.core.models import TenantModel

# Modèles volontairement hors TenantModel : globaux, racine d'isolation, ou journaux sans FK.
NON_TENANT_ALLOWLIST = {
    "tenants.Company",      # racine d'isolation
    "accounts.User",        # identité globale
    "accounts.Permission",  # catalogue global
    "accounts.UserRecoveryCode",  # liés à l'identité globale
    "accounts.UserToken",         # idem (invitation / réinitialisation)
    "accounts.UserSession",       # idem : session d'un utilisateur GLOBAL, filtrée par utilisateur dans chaque requête
    "core.OutboxEvent",     # outbox (company_id nullable, sans FK)
    "audit.AuditLog",       # journal immuable (company_id nullable, sans FK)
    "localization.RuleSet",     # jeux de règles : données GLOBALES versionnées
    "localization.PayCeiling",
    "localization.Contribution",
    "localization.TaxBracket",
}
FRAMEWORK_APPS = {"auth", "contenttypes", "sessions"}


def test_every_business_model_is_tenant_scoped():
    offenders = [
        m._meta.label
        for m in apps.get_models()
        if m._meta.app_label not in FRAMEWORK_APPS
        and not issubclass(m, TenantModel)
        and m._meta.label not in NON_TENANT_ALLOWLIST
    ]
    assert offenders == [], f"Modèles sans TenantModel ni liste blanche : {offenders}"


def _iter_views(patterns):
    for p in patterns:
        if isinstance(p, URLResolver):
            yield from _iter_views(p.url_patterns)
        elif isinstance(p, URLPattern):
            cls = getattr(p.callback, "cls", None)
            if cls is not None and issubclass(cls, APIView):
                yield cls


def test_every_api_view_declares_its_permission():
    """Une vue doit déclarer `required_permission`, ou surcharger explicitement permission_classes."""
    offenders = []
    for view in _iter_views(get_resolver().url_patterns):
        explicit = any(issubclass(c, (AllowAny, IsAuthenticated)) for c in view.permission_classes)
        if not explicit and getattr(view, "required_permission", None) is None:
            offenders.append(view.__qualname__)
    assert offenders == [], f"Vues sans permission déclarée : {offenders}"
