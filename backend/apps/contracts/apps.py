from django.apps import AppConfig


class ContractsConfig(AppConfig):
    name = "apps.contracts"
    label = "contracts"

    def ready(self):
        from apps.core import permission_registry

        from . import permissions

        permission_registry.register("contracts", permissions.CATALOG, sensitive=permissions.SENSITIVE)

        from apps.core import hooks

        from . import services

        hooks.register("employee.exited", services.on_employee_exited)
