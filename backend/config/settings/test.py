import os

os.environ.setdefault("DJANGO_SECRET_KEY", "test-secret")
os.environ.setdefault("MYSQL_PASSWORD", "unused")
os.environ.setdefault("FIELD_ENCRYPTION_KEY", "ZGV2LW9ubHkta2V5LWZvci1sb2NhbC10ZXN0aW5nLTA=")

from .base import *  # noqa: E402,F401,F403

# Tests : SQLite en mémoire, cache local, hash rapide (Argon2 reste le hash de production).
DATABASES = {"default": {"ENGINE": "django.db.backends.sqlite3", "NAME": ":memory:"}}
CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}
SESSION_ENGINE = "django.contrib.sessions.backends.db"
PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]
AUTH_PASSWORD_VALIDATORS = []
SESSION_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False
ALLOWED_HOSTS = ["testserver"]
REST_FRAMEWORK = {**REST_FRAMEWORK, "DEFAULT_THROTTLE_RATES": {"login": "1000/min", "password_reset": "1000/min", "token": "1000/min", "device_ingest": "100000/min"}}  # noqa: F405
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
ENABLE_API_DOCS = True
TRUSTED_PROXY_HOPS = 1
