from apps.audit.models import AuditLog
from apps.core import events, relay
from apps.core.models import OutboxEvent


def test_relay_turns_events_into_audit_rows(make_company):
    company = make_company()  # publie company.created et membership.created
    assert OutboxEvent.objects.filter(status="pending").count() >= 2
    relay.relay_pending()
    assert not OutboxEvent.objects.filter(status="pending").exists()
    actions = set(AuditLog.objects.filter(company_id=company.id).values_list("action", flat=True))
    assert {"company.created", "membership.created"} <= actions


def test_failed_handler_retries_then_fails(db, monkeypatch):
    events.publish("x.y", aggregate_type="x", aggregate_id=1, company_id=None)

    def boom(_event):
        raise RuntimeError("boom")

    monkeypatch.setattr(relay, "_handlers", [boom])
    for _ in range(relay.MAX_ATTEMPTS):
        relay.relay_pending()
    event = OutboxEvent.objects.get()
    assert event.status == "failed" and event.attempts == relay.MAX_ATTEMPTS
