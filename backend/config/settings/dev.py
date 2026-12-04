import os

os.environ.setdefault("DJANGO_SECRET_KEY", "dev-only-not-for-production")
os.environ.setdefault("MYSQL_PASSWORD", os.environ.get("MYSQL_PASSWORD", "change-me"))
os.environ.setdefault("FIELD_ENCRYPTION_KEY", "ZGV2LW9ubHkta2V5LWZvci1sb2NhbC10ZXN0aW5nLTA=")

from .base import *  # noqa: E402,F401,F403

DEBUG = True
ALLOWED_HOSTS = ["*"]
SESSION_COOKIE_SECURE = False
CSRF_COOKIE_SECURE = False
ENABLE_API_DOCS = True
