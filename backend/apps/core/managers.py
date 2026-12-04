from django.db import models

from .tenant_context import require_tenant_id


class TenantManager(models.Manager):
    """Manager par défaut des modèles métier.

    Sans tenant courant il LÈVE `TenantNotSet` au lieu de tout renvoyer.
    Les accès hors tenant passent par `Model.unscoped` (revus explicitement).
    """

    def get_queryset(self):
        return super().get_queryset().filter(company_id=require_tenant_id())
