"""Inversion de dépendance : le moteur ne connaît pas les modules métier. Un module (ex. leaves) enregistre, dans
`AppConfig.ready`, un gestionnaire par code de demande. Les gestionnaires s'exécutent DANS la transaction de la décision :
s'ils échouent, la décision est annulée. Jamais de code saisi par l'utilisateur : seulement des fonctions du dépôt."""
from collections.abc import Callable
from dataclasses import dataclass


@dataclass(frozen=True)
class Handler:
    on_approved: Callable   # (instance) -> None
    on_rejected: Callable   # (instance) -> None
    on_cancelled: Callable  # (instance) -> None
    describe: Callable | None = None  # (instance) -> dict[str, str] : résumé lisible pour l'approbateur


_handlers: dict[str, Handler] = {}


def register(code: str, *, on_approved, on_rejected, on_cancelled, describe=None) -> None:
    _handlers[code] = Handler(on_approved, on_rejected, on_cancelled, describe)


def get(code: str) -> Handler | None:
    return _handlers.get(code)


def is_registered(code: str) -> bool:
    return code in _handlers


def clear() -> None:  # tests
    _handlers.clear()


def describe(instance) -> dict[str, str] | None:
    """Résumé de l'objet à décider, fourni par le module métier (texte seulement, jamais de donnée sensible).
    Un module sans résumé, ou un résumé en échec, ne casse jamais la liste des tâches."""
    handler = _handlers.get(instance.definition.code)
    if handler is None or handler.describe is None:
        return None
    try:
        data = handler.describe(instance)
    except Exception:  # noqa: BLE001 - le résumé est un confort d'affichage
        return None
    return {str(k): str(v) for k, v in data.items()} if data else None
