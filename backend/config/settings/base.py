import os
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent.parent


def env(name, default=None, required=False):
    value = os.environ.get(name, default)
    if required and value is None:
        raise RuntimeError(f"Variable d'environnement manquante : {name}")
    return value


SECRET_KEY = env("DJANGO_SECRET_KEY", required=True)
DEBUG = False
ALLOWED_HOSTS = env("DJANGO_ALLOWED_HOSTS", "").split(",") if env("DJANGO_ALLOWED_HOSTS") else []

INSTALLED_APPS = [
    "django.contrib.contenttypes",
    "django.contrib.auth",
    "django.contrib.sessions",
    "rest_framework",
    "django_filters",
    "drf_spectacular",
    "apps.core",
    "apps.tenants",
    "apps.accounts",
    "apps.audit",
    "apps.localization",
    "apps.payroll",
    "apps.attendance",
    "apps.organization",
    "apps.employees",
    "apps.contracts",
    "apps.workflows",
    "apps.leaves",
    "apps.notifications",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "apps.core.middleware.RequestContextMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "apps.accounts.session_policy.AbsoluteSessionMiddleware",
    "apps.accounts.middleware.TenantMiddleware",
]

ROOT_URLCONF = "config.urls"
WSGI_APPLICATION = "config.wsgi.application"

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.mysql",
        "NAME": env("MYSQL_DATABASE", "sirh"),
        "USER": env("MYSQL_USER", "sirh"),
        "PASSWORD": env("MYSQL_PASSWORD", required=True),
        "HOST": env("MYSQL_HOST", "mysql"),
        "PORT": env("MYSQL_PORT", "3306"),
        "OPTIONS": {"charset": "utf8mb4"},
    }
}

AUTH_USER_MODEL = "accounts.User"
AUTHENTICATION_BACKENDS = ["django.contrib.auth.backends.ModelBackend"]
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.Argon2PasswordHasher",
]
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 12}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]

REDIS_URL = env("REDIS_URL", "redis://redis:6379/0")
CACHES = {
    "default": {
        "BACKEND": "django_redis.cache.RedisCache",
        "LOCATION": REDIS_URL,
        "OPTIONS": {"CLIENT_CLASS": "django_redis.client.DefaultClient"},
    }
}

# Sessions serveur (ADR D3) : cookie HttpOnly, contenu dans Redis.
SESSION_ENGINE = "django.contrib.sessions.backends.cache"
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_SECURE = True
SESSION_COOKIE_AGE = 60 * 60 * 8  # expiration absolue
SESSION_SAVE_EVERY_REQUEST = True  # durée glissante
CSRF_COOKIE_SECURE = True
CSRF_COOKIE_SAMESITE = "Lax"

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework.authentication.SessionAuthentication"],
    # Refus par défaut : une vue sans `required_permission` est refusée.
    "DEFAULT_PERMISSION_CLASSES": ["apps.accounts.api_permissions.RequirePermission"],
    "EXCEPTION_HANDLER": "apps.core.exceptions.api_exception_handler",
    # Nombre de proxys de confiance devant Django (Nginx = 1) : DRF n'utilise que la dernière entrée
    # de X-Forwarded-For, sinon le throttle serait contournable en forgeant l'en-tête.
    "NUM_PROXIES": int(env("TRUSTED_PROXY_HOPS", "1")),
    "DEFAULT_THROTTLE_RATES": {"login": env("LOGIN_THROTTLE_RATE", "10/min"), "password_reset": "5/min", "token": "10/min", "device_ingest": "600/min"},
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_PAGINATION_CLASS": "apps.core.pagination.StandardPagination",
    "DEFAULT_FILTER_BACKENDS": ["django_filters.rest_framework.DjangoFilterBackend", "rest_framework.filters.OrderingFilter"],
    "DEFAULT_SCHEMA_CLASS": "drf_spectacular.openapi.AutoSchema",
}

LANGUAGE_CODE = "fr"
TIME_ZONE = "UTC"
USE_TZ = True
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

# Verrouillage de compte
LOGIN_MAX_FAILURES = 5
LOGIN_LOCK_MINUTES = 15

# Celery
CELERY_BROKER_URL = REDIS_URL
CELERY_TASK_ACKS_LATE = True
CELERY_TASK_ROUTES = {"apps.core.tasks.*": {"queue": "default"}, "apps.workflows.tasks.*": {"queue": "default"}}
CELERY_BEAT_SCHEDULE = {
    "relay-outbox": {"task": "apps.core.tasks.relay_outbox", "schedule": 5.0},
    "workflows-process-overdue": {"task": "apps.workflows.tasks.process_overdue_tasks", "schedule": 300.0},
}

SPECTACULAR_SETTINGS = {
    "TITLE": "SIRH API",
    "DESCRIPTION": "API SIRH multi-entreprises. Session + CSRF ; en-tête X-Company-Id pour choisir l'entreprise active.",
    "VERSION": "1.0.0",
    "SERVE_INCLUDE_SCHEMA": False,
    "DEFAULT_GENERATOR_CLASS": "apps.core.schema.TenantSafeSchemaGenerator",
    # Noms explicites des énumérations dont le champ porte le même nom dans plusieurs modules (kind, status).
    "ENUM_NAME_OVERRIDES": {
        "DeviceStatusEnum": "apps.attendance.models.Device.STATUS",
        "AnomalyStatusEnum": "apps.attendance.models.AttendanceAnomaly.STATUS",
        "CorrectionStatusEnum": "apps.attendance.models.AttendanceCorrection.STATUS",
        "CorrectionKindEnum": "apps.attendance.models.AttendanceCorrection.KINDS",
        "EmployeeStatusEnum": "apps.employees.models.Employee.STATUS",
        "ContractStatusEnum": "apps.contracts.models.Contract.STATUS",
        "ContractRuleStatusEnum": "apps.contracts.models.ContractTypeRule.STATUS",
        "ContractRuleKindEnum": "apps.contracts.models.ContractTypeRule.KINDS",
        "WorkflowInstanceStatusEnum": "apps.workflows.models.WorkflowInstance.STATUS",
        "WorkflowTaskStatusEnum": "apps.workflows.models.WorkflowTask.STATUS",
    },
    "SERVE_PERMISSIONS": ["rest_framework.permissions.IsAuthenticated"],
}

# Chiffrement des champs sensibles (secret TOTP). Clé GLOBALE provisoire : la politique de clés
# (par tenant, rotation) reste à décider (architecture.md §13).
FIELD_ENCRYPTION_KEY = env("FIELD_ENCRYPTION_KEY", required=True)

# E-mails (invitation, réinitialisation). Console par défaut ; SMTP via variables d'environnement.
EMAIL_BACKEND = env("EMAIL_BACKEND", "django.core.mail.backends.console.EmailBackend")
EMAIL_HOST = env("EMAIL_HOST", "")
EMAIL_PORT = int(env("EMAIL_PORT", "587"))
EMAIL_HOST_USER = env("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = env("EMAIL_USE_TLS", "true") == "true"
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", "no-reply@sirh.local")
FRONTEND_URL = env("FRONTEND_URL", "http://localhost:8080")

TOKEN_TTL_HOURS = {"invite": 72, "reset": 1}
TWO_FACTOR_CHALLENGE_SECONDS = 300

# --- Durcissement ---------------------------------------------------------------------------
TRUSTED_PROXY_HOPS = int(env("TRUSTED_PROXY_HOPS", "1"))
SESSION_ABSOLUTE_SECONDS = int(env("SESSION_ABSOLUTE_SECONDS", str(12 * 3600)))
X_FRAME_OPTIONS = "DENY"
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "same-origin"
SECURE_CROSS_ORIGIN_OPENER_POLICY = "same-origin"
# Pas de CORS : aucune application tierce n'appelle l'API depuis un autre domaine (ADR D4).
# N'ajoutez django-cors-headers qu'avec une liste blanche explicite, jamais "*" avec credentials.

# Documentation OpenAPI : désactivée par défaut hors développement (Swagger charge un script CDN).
ENABLE_API_DOCS = env("ENABLE_API_DOCS", "false") == "true"

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"plain": {"format": "%(asctime)s %(levelname)s %(name)s %(message)s"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "plain"}},
    "root": {"handlers": ["console"], "level": "INFO"},
    "loggers": {"django.security": {"level": "WARNING"}, "apps.security": {"level": "INFO"}},
}

# 2FA obligatoire pour les permissions SENSIBLES (architecture.md §6). Désactivée par défaut en dev/test pour ne pas
# gêner le développement ; config.settings.prod la force. Voir core.permission_registry pour la liste des codes sensibles.
ENFORCE_2FA_FOR_SENSITIVE = env("ENFORCE_2FA_FOR_SENSITIVE", "false") == "true"

# --- Pointage (apps/attendance) ----------------------------------------------------------------------------------
ATTENDANCE_AUTH_WINDOW_SECONDS = 300          # tolérance d'horloge d'une requête signée (anti-rejeu)
ATTENDANCE_NONCE_TTL_SECONDS = 900            # un identifiant de requête ne sert qu'une fois pendant ce délai
ATTENDANCE_DEVICE_RATE_PER_MINUTE = 120       # requêtes authentifiées par terminal et par minute
ATTENDANCE_SECRET_GRACE_HOURS = 24            # l'ancien secret reste valable pendant la rotation
# Interrogation (pull) : AUCUN réseau autorisé par défaut (garde SSRF). Lister les plages des pointeuses, ex. "10.20.0.0/16".
ATTENDANCE_PULL_ALLOWED_CIDRS = [c.strip() for c in env("ATTENDANCE_PULL_ALLOWED_CIDRS", "").split(",") if c.strip()]
CELERY_BEAT_SCHEDULE.update({
    "attendance-sync-pull-devices": {"task": "apps.attendance.tasks.sync_pull_devices", "schedule": 60.0},
    "attendance-detect-silent-devices": {"task": "apps.attendance.tasks.detect_silent_devices", "schedule": 300.0},
    "attendance-purge-expired": {"task": "apps.attendance.tasks.purge_expired", "schedule": 86400.0},
})
