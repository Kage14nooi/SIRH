from django.apps import AppConfig


class WorkflowsConfig(AppConfig):
    name = "apps.workflows"
    label = "workflows"

    def ready(self):
        from apps.core import permission_registry

        from . import permissions

        permission_registry.register("workflows", permissions.CATALOG, sensitive=permissions.SENSITIVE, employee=(permissions.TASK_ACT,))
