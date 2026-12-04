from django.db import models


class ImmutableError(Exception):
    pass


class AuditQuerySet(models.QuerySet):
    def update(self, **kwargs):
        raise ImmutableError("Le journal d'audit est immuable.")

    def delete(self):
        raise ImmutableError("Le journal d'audit est immuable.")

    def bulk_update(self, *args, **kwargs):
        raise ImmutableError("Le journal d'audit est immuable.")


class AuditLog(models.Model):
    """Journal append-only. Pas de FK (l'audit survit à tout) ; company_id NULL = action plateforme.
    N'est pas un TenantModel : liste blanche du test d'architecture ; lecture via selectors scopés."""

    company_id = models.BigIntegerField(null=True)
    occurred_at = models.DateTimeField()
    user_id = models.BigIntegerField(null=True)
    action = models.CharField(max_length=60)
    object_type = models.CharField(max_length=40)
    object_id = models.BigIntegerField(null=True)
    changes = models.JSONField(null=True)  # champs sensibles : nom du champ seulement
    ip_address = models.CharField(max_length=45, null=True)
    request_id = models.CharField(max_length=36, null=True)

    objects = AuditQuerySet.as_manager()

    class Meta:
        db_table = "audit_log"
        indexes = [
            models.Index(fields=["company_id", "object_type", "object_id", "occurred_at"], name="ix_audit_object"),
            models.Index(fields=["company_id", "user_id", "occurred_at"], name="ix_audit_user"),
            models.Index(fields=["company_id", "occurred_at"], name="ix_audit_time"),
        ]

    def save(self, *args, **kwargs):
        if self.pk is not None:
            raise ImmutableError("Le journal d'audit est immuable.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise ImmutableError("Le journal d'audit est immuable.")
