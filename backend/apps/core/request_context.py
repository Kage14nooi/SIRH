"""Contexte de requête (corrélation, IP, acteur) lu par l'outbox pour l'audit."""
from contextvars import ContextVar
from dataclasses import dataclass


@dataclass(frozen=True)
class RequestInfo:
    request_id: str | None = None
    ip_address: str | None = None
    user_id: int | None = None


_info: ContextVar[RequestInfo] = ContextVar("request_info", default=RequestInfo())


def get_request_info() -> RequestInfo:
    return _info.get()


def set_request_info(info: RequestInfo):
    return _info.set(info)


def reset_request_info(token) -> None:
    _info.reset(token)


# Cache des permissions EFFECTIVES pour la durée d'UNE requête (None hors requête : aucun cache, tests et tâches).
# Évite de réinterroger la base à chaque contrôle de permission au sein d'une même requête.
permission_cache: ContextVar[dict | None] = ContextVar("permission_cache", default=None)
