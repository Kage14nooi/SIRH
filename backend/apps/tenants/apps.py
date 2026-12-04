from django.apps import AppConfig


class TenantsConfig(AppConfig):
    name = "apps.tenants"
    label = "tenants"

    def ready(self):
        from apps.core import permission_registry

        from . import permissions

        permission_registry.register("tenants", permissions.CATALOG)
