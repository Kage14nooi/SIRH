from django.apps import AppConfig


class LeavesConfig(AppConfig):
    name = "apps.leaves"
    label = "leaves"

    def ready(self):
        from apps.core import permission_registry
        from apps.workflows import registry

        from . import permissions, services

        permission_registry.register("leaves", permissions.CATALOG, sensitive=permissions.SENSITIVE,
                                     employee=(permissions.REQUEST_CREATE, permissions.TYPE_READ))
        registry.register(services.WORKFLOW_CODE, on_approved=services.on_approved, on_rejected=services.on_rejected,
                          on_cancelled=services.on_cancelled, describe=services.describe)
