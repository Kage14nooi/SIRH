from django.apps import AppConfig


class OrganizationConfig(AppConfig):
    name = "apps.organization"
    label = "organization"

    def ready(self):
        from apps.core import permission_registry

        from . import permissions

        permission_registry.register("organization", permissions.CATALOG)
