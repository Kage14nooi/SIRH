from django.apps import AppConfig


class AuditConfig(AppConfig):
    name = "apps.audit"
    label = "audit"

    def ready(self):
        from apps.core import permission_registry
        from apps.core.relay import register_handler

        from . import permissions
        from .handlers import record_from_outbox

        permission_registry.register("audit", permissions.CATALOG, sensitive=permissions.SENSITIVE)
        register_handler(record_from_outbox)
