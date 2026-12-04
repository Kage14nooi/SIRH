"""Registre des connecteurs. Une marque = une entrée ; le reste du système ne connaît que ce registre."""
from __future__ import annotations

from .base import Connector

_registry: dict[str, Connector] = {}


def register(connector: Connector) -> Connector:
    vendor = connector.vendor
    if not vendor or vendor != vendor.lower() or not vendor.replace("_", "").isalnum():
        raise ValueError(f"identifiant de fabricant invalide : {vendor!r}")
    if vendor in _registry and type(_registry[vendor]) is not type(connector):
        raise ValueError(f"connecteur déjà enregistré pour {vendor}")
    _registry[vendor] = connector
    return connector


def get(vendor: str) -> Connector:
    try:
        return _registry[vendor]
    except KeyError:
        raise KeyError(f"aucun connecteur pour le fabricant « {vendor} »") from None


def available() -> list[Connector]:
    return [_registry[k] for k in sorted(_registry)]


def supports(vendor: str, model: str) -> bool:
    c = _registry.get(vendor)
    return bool(c) and ("*" in c.models or model in c.models)
