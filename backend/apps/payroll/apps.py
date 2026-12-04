from django.apps import AppConfig


class PayrollConfig(AppConfig):
    name = "apps.payroll"
    label = "payroll"

    def ready(self):
        from apps.core import permission_registry

        from . import permissions

        permission_registry.register("payroll", permissions.CATALOG, sensitive=permissions.SENSITIVE)
