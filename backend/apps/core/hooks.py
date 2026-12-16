"""Points d'extension entre apps, sans dépendance inversée.

Une app de bas niveau (ex. employees) annonce un fait (`run("employee.exited", ...)`) ; une app de plus haut niveau
(ex. contracts) y réagit en enregistrant un gestionnaire dans `AppConfig.ready`. Les gestionnaires s'exécutent
SYNCHRONEMENT dans la transaction de l'appelant : si l'un échoue, tout est annulé (cohérence avant tout).
Pour un effet différé ou externe, utiliser l'outbox (`core.events`), pas ce mécanisme."""
from collections import defaultdict
from collections.abc import Callable

_handlers: dict[str, list[Callable]] = defaultdict(list)


def register(event: str, handler: Callable) -> None:
    if handler not in _handlers[event]:
        _handlers[event].append(handler)


def run(event: str, **payload) -> None:
    for handler in list(_handlers[event]):
        handler(**payload)


def clear(event: str | None = None) -> None:  # pour les tests
    if event is None:
        _handlers.clear()
    else:
        _handlers.pop(event, None)
