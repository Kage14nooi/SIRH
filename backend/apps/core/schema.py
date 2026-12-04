from drf_spectacular.generators import SchemaGenerator

from .tenant_context import tenant_context

INTROSPECTION_TENANT_ID = -1  # ne correspond à aucune entreprise : aucune donnée lisible


class TenantSafeSchemaGenerator(SchemaGenerator):
    """L'introspection (django-filter, serializers) touche les managers par défaut, qui échouent
    sans tenant. On génère le schéma dans un tenant factice plutôt que d'affaiblir le manager."""

    def get_schema(self, *args, **kwargs):
        with tenant_context(INTROSPECTION_TENANT_ID):
            return super().get_schema(*args, **kwargs)
