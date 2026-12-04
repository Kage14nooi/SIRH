from django.apps import AppConfig


class AuditConfig(AppConfig):
    name = "apps.audit"
    label = "audit"

    def ready(self):
        from apps.core.relay import register_handler

        from .handlers import record_from_outbox

        register_handler(record_from_outbox)
