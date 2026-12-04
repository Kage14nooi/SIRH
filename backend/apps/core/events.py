"""Publication d'événements métier dans l'outbox (même transaction que la donnée)."""
from .models import OutboxEvent
from .request_context import get_request_info
from .tenant_context import get_current_tenant_id


def publish(
    event_type: str,
    *,
    aggregate_type: str,
    aggregate_id: int,
    changes: dict | None = None,
    company_id: int | None = None,
) -> OutboxEvent:
    """`changes` ne doit JAMAIS contenir de valeur sensible (mot de passe, IBAN, salaire) :
    pour ces champs, ne fournir que leur nom."""
    info = get_request_info()
    return OutboxEvent.objects.create(
        company_id=company_id if company_id is not None else get_current_tenant_id(),
        event_type=event_type,
        aggregate_type=aggregate_type,
        aggregate_id=aggregate_id,
        payload={
            "changes": changes,
            "ctx": {
                "user_id": info.user_id,
                "ip": info.ip_address,
                "request_id": info.request_id,
            },
        },
    )
