"""Production : refuse de démarrer avec une configuration dangereuse (échec fermé)."""
from django.core.exceptions import ImproperlyConfigured

from .base import *  # noqa: F401,F403
from .base import env

DEBUG = False

_PLACEHOLDERS = ("change-me", "dev-only", "test-secret", "changeme", "secret")


def _require_strong(name: str, value: str, min_len: int) -> None:
    if len(value) < min_len or any(p in value.lower() for p in _PLACEHOLDERS):
        raise ImproperlyConfigured(f"{name} est vide, trop court ou ressemble à une valeur d'exemple.")


_require_strong("DJANGO_SECRET_KEY", SECRET_KEY, 50)  # noqa: F405
_require_strong("FIELD_ENCRYPTION_KEY", FIELD_ENCRYPTION_KEY, 40)  # noqa: F405
_require_strong("MYSQL_PASSWORD", DATABASES["default"]["PASSWORD"], 16)  # noqa: F405

_hosts = [h.strip() for h in env("DJANGO_ALLOWED_HOSTS", "").split(",") if h.strip()]
if not _hosts or "*" in _hosts:
    raise ImproperlyConfigured("DJANGO_ALLOWED_HOSTS doit lister les noms d'hôte exacts (pas de '*').")
ALLOWED_HOSTS = _hosts
CSRF_TRUSTED_ORIGINS = [o.strip() for o in env("CSRF_TRUSTED_ORIGINS", "").split(",") if o.strip()]

# TLS terminé au reverse proxy : Django doit le savoir (cookies Secure, CSRF, redirections).
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = True
SECURE_HSTS_SECONDS = 31536000
SECURE_HSTS_INCLUDE_SUBDOMAINS = True
# Le « preload » (liste des navigateurs) est un engagement quasi irréversible : décision métier explicite.
SILENCED_SYSTEM_CHECKS = ["security.W021"]
SESSION_COOKIE_SECURE = True
CSRF_COOKIE_SECURE = True
USE_X_FORWARDED_HOST = False
ENABLE_API_DOCS = env("ENABLE_API_DOCS", "false") == "true"
# En production la 2FA des permissions sensibles n'est pas optionnelle (aucune variable d'environnement ne la retire).
ENFORCE_2FA_FOR_SENSITIVE = True
