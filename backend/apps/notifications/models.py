import uuid

from django.conf import settings
from django.db import models

from apps.core.models import TenantModel


class Notification(TenantModel):
    """Notification intégrée à l'application. Pas de texte stocké : un `kind` (type d'événement) et des `params` neutres,
    le texte est produit côté interface dans la langue de l'utilisateur. Jamais de donnée sensible dans `params`."""

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    kind = models.CharField(max_length=60)
    params = models.JSONField(default=dict)
    source_event_id = models.BigIntegerField()  # idempotence : un événement notifie un utilisateur une seule fois
    read_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "notification"
        indexes = [models.Index(fields=["company", "user", "read_at", "id"], name="ix_notification_inbox")]
        constraints = [models.UniqueConstraint(fields=["user", "source_event_id"], name="uq_notification_event_user")]
