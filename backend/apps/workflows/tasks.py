from celery import shared_task

from . import services


@shared_task(name="apps.workflows.tasks.process_overdue_tasks")
def process_overdue_tasks() -> dict:
    """Beat : rappels et escalades des tâches en retard (idempotent, par entreprise et par pages)."""
    return services.process_overdue()
