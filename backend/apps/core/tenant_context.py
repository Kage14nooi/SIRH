"""Tenant courant de la requête ou de la tâche (échec fermé si absent)."""
from contextlib import contextmanager
from contextvars import ContextVar

_current_tenant_id: ContextVar[int | None] = ContextVar("current_tenant_id", default=None)


class TenantNotSet(Exception):
    """Une requête métier a été tentée sans tenant courant."""


def get_current_tenant_id() -> int | None:
    return _current_tenant_id.get()


def require_tenant_id() -> int:
    tenant_id = _current_tenant_id.get()
    if tenant_id is None:
        raise TenantNotSet("Aucun tenant courant : accès aux données métier refusé.")
    return tenant_id


def set_tenant(company_id: int):
    """Retourne un jeton à passer à `reset_tenant`."""
    return _current_tenant_id.set(company_id)


def reset_tenant(token) -> None:
    _current_tenant_id.reset(token)


@contextmanager
def tenant_context(company_id: int):
    """Contexte explicite (tâches Celery, commandes, tests)."""
    token = set_tenant(company_id)
    try:
        yield
    finally:
        reset_tenant(token)
