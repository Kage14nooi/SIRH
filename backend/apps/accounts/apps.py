from django.apps import AppConfig


class AccountsConfig(AppConfig):
    name = "apps.accounts"
    label = "accounts"

    def ready(self):
        from apps.core import permission_registry

        from . import permissions

        permission_registry.register("accounts", permissions.CATALOG, sensitive=permissions.SENSITIVE)
