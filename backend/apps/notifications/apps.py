from django.apps import AppConfig


class NotificationsConfig(AppConfig):
    name = "apps.notifications"
    label = "notifications"

    def ready(self):
        from apps.core import permission_registry
        from apps.core.relay import register_handler

        from . import permissions
        from .handlers import notify_from_outbox

        permission_registry.register("notifications", permissions.CATALOG, employee=(permissions.INBOX_USE,))
        register_handler(notify_from_outbox)
