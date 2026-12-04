from django.db import models

from .managers import TenantManager
from .tenant_context import get_current_tenant_id, require_tenant_id


class TenantModel(models.Model):
    """Base de tout modèle métier : appartient à exactement une entreprise."""

    company = models.ForeignKey(
        "tenants.Company", on_delete=models.PROTECT, related_name="+", db_index=True
    )

    objects = TenantManager()  # scopé, échec fermé (manager par défaut)
    unscoped = models.Manager()  # accès explicite hors tenant : à utiliser avec parcimonie

    class Meta:
        abstract = True

    def save(self, *args, **kwargs):
        current = get_current_tenant_id()
        if self.company_id is None:
            self.company_id = require_tenant_id()
        elif current is not None and self.company_id != current:
            raise PermissionError("Écriture inter-tenant refusée.")
        super().save(*args, **kwargs)


class OutboxEvent(models.Model):
    """Outbox transactionnelle : écrite dans la même transaction que la donnée métier.

    Pas de FK volontairement (voir 10_transverse.sql). `company_id` NULL = événement plateforme.
    N'est pas un TenantModel : liste blanche du test d'architecture.
    """

    STATUS_CHOICES = [("pending", "pending"), ("published", "published"), ("failed", "failed")]

    company_id = models.BigIntegerField(null=True, db_index=True)
    event_type = models.CharField(max_length=60)
    aggregate_type = models.CharField(max_length=40)
    aggregate_id = models.BigIntegerField()
    payload = models.JSONField(default=dict)
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default="pending")
    attempts = models.PositiveSmallIntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    published_at = models.DateTimeField(null=True)

    class Meta:
        db_table = "outbox_event"
        indexes = [models.Index(fields=["status", "id"], name="ix_outbox_pending")]
