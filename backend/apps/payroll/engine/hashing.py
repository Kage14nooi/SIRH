"""Empreintes canoniques : même contenu => même hash, quel que soit l'ordre des clés."""
import hashlib
import json
from datetime import date
from decimal import Decimal


def _default(value):
    if isinstance(value, Decimal):
        return format(value, "f")  # jamais de notation scientifique, jamais float
    if isinstance(value, date):
        return value.isoformat()
    raise TypeError(f"type non sérialisable : {type(value)!r}")


def canonical_json(data) -> str:
    return json.dumps(data, sort_keys=True, separators=(",", ":"), ensure_ascii=False, default=_default)


def checksum(data) -> str:
    return hashlib.sha256(canonical_json(data).encode("utf-8")).hexdigest()
