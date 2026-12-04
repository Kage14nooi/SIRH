from .models import AuditLog


def record_from_outbox(event) -> None:
    """Transforme chaque événement outbox en ligne d'audit (appelé par le relais)."""
    ctx = (event.payload or {}).get("ctx") or {}
    AuditLog.objects.create(
        company_id=event.company_id,
        occurred_at=event.created_at,
        user_id=ctx.get("user_id"),
        action=event.event_type,
        object_type=event.aggregate_type,
        object_id=event.aggregate_id,
        changes=(event.payload or {}).get("changes"),
        ip_address=ctx.get("ip"),
        request_id=ctx.get("request_id"),
    )
