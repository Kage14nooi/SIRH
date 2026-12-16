from django.apps import AppConfig


class EmployeesConfig(AppConfig):
    name = "apps.employees"
    label = "employees"

    def ready(self):
        from apps.core import permission_registry

        from . import permissions

        permission_registry.register("employees", permissions.CATALOG, sensitive=permissions.SENSITIVE)
