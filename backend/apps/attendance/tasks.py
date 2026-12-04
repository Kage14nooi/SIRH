from celery import shared_task

from . import retention, sync


@shared_task(name="apps.attendance.tasks.sync_pull_devices")
def sync_pull_devices() -> dict:
    return sync.sync_due_devices()


@shared_task(name="apps.attendance.tasks.detect_silent_devices")
def detect_silent_devices() -> int:
    return sync.detect_silent_devices()


@shared_task(name="apps.attendance.tasks.purge_expired")
def purge_expired() -> dict:
    return {str(k): v for k, v in retention.purge_expired().items()}
