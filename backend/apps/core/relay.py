"""Relais de l'outbox : livre chaque événement aux handlers enregistrés.

Chaque événement est traité dans UNE transaction avec ses handlers (écritures en base
uniquement) : un échec annule les effets du handler et incrémente `attempts`.
"""
import logging
from collections.abc import Callable

from django.db import transaction
from django.utils import timezone

from .models import OutboxEvent

logger = logging.getLogger(__name__)

MAX_ATTEMPTS = 5
_handlers: list[Callable[[OutboxEvent], None]] = []


def register_handler(handler: Callable[[OutboxEvent], None]) -> None:
    if handler not in _handlers:
        _handlers.append(handler)


def relay_pending(batch_size: int = 100) -> int:
    ids = list(
        OutboxEvent.objects.filter(status="pending")
        .order_by("id")
        .values_list("id", flat=True)[:batch_size]
    )
    published = 0
    for event_id in ids:
        with transaction.atomic():
            event = (
                OutboxEvent.objects.select_for_update(skip_locked=True)
                .filter(id=event_id, status="pending")
                .first()
            )
            if event is None:
                continue
            try:
                with transaction.atomic():  # savepoint : annule les écritures du handler en échec
                    for handler in _handlers:
                        handler(event)
            except Exception:
                logger.exception("Échec du traitement de l'événement outbox %s", event_id)
                event.attempts += 1
                if event.attempts >= MAX_ATTEMPTS:
                    event.status = "failed"
                    # Perte d'audit potentielle : doit déclencher une alerte (logs -> supervision).
                    logger.error("outbox_event_permanently_failed id=%s type=%s", event_id, event.event_type)
                event.save(update_fields=["attempts", "status"])
                continue
            event.status = "published"
            event.published_at = timezone.now()
            event.save(update_fields=["status", "published_at"])
            published += 1
    return published
