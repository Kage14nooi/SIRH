"""Consommateur de l'outbox. Un producteur désigne ses destinataires dans `changes["notify"]` (identifiants d'utilisateurs) ;
ce module ne connaît aucune app métier. Garde-fous : seuls les membres ACTIFS de l'entreprise de l'événement sont notifiés
(un producteur fautif ne peut pas notifier un autre tenant) ; rejouer l'événement ne crée pas de doublon."""
from apps.accounts.models import Membership

from .models import Notification

MAX_RECIPIENTS = 200
SAFE_PARAMS = ("code", "target_type", "target_id", "step", "version", "valid_from", "valid_to")  # liste blanche : rien d'autre n'est copié


def notify_from_outbox(event) -> None:
    changes = (event.payload or {}).get("changes") or {}
    wanted = changes.get("notify")
    if not wanted or event.company_id is None:
        return
    ids = {int(u) for u in wanted if isinstance(u, int) and not isinstance(u, bool)}
    allowed = set(Membership.unscoped.filter(company_id=event.company_id, status="active", user_id__in=list(ids)[:MAX_RECIPIENTS])
                  .values_list("user_id", flat=True))
    params = {k: changes[k] for k in SAFE_PARAMS if k in changes}
    done = set(Notification.unscoped.filter(source_event_id=event.id, user_id__in=allowed).values_list("user_id", flat=True))
    for user_id in sorted(allowed - done):
        Notification.unscoped.create(company_id=event.company_id, user_id=user_id, kind=event.event_type, params=params,
                                     source_event_id=event.id)
