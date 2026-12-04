from django.apps import AppConfig


class AttendanceConfig(AppConfig):
    name = "apps.attendance"
    label = "attendance"

    def ready(self):
        from apps.core import permission_registry

        from . import connectors  # noqa: F401  (enregistre les connecteurs livrés)
        from . import permissions

        permission_registry.register("attendance", permissions.CATALOG, sensitive=permissions.SENSITIVE)
