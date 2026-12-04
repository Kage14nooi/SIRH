import pytest
from django.utils import timezone

from apps.audit.models import AuditLog, ImmutableError


@pytest.fixture
def entry(db):
    return AuditLog.objects.create(occurred_at=timezone.now(), action="a.b", object_type="x", object_id=1)


def test_cannot_update_instance(entry):
    entry.action = "hack"
    with pytest.raises(ImmutableError):
        entry.save()


def test_cannot_delete_instance(entry):
    with pytest.raises(ImmutableError):
        entry.delete()


def test_cannot_bulk_update_or_delete(entry):
    with pytest.raises(ImmutableError):
        AuditLog.objects.all().update(action="hack")
    with pytest.raises(ImmutableError):
        AuditLog.objects.all().delete()
