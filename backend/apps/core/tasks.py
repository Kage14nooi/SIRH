from celery import shared_task

from .relay import relay_pending


@shared_task(name="apps.core.tasks.relay_outbox")
def relay_outbox() -> int:
    return relay_pending()
