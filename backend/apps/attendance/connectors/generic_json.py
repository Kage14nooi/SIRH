"""Connecteur de RÉFÉRENCE : protocole JSON neutre, indépendant de tout fabricant.

Il sert de spécification pour un passerelle/équipement qui sait envoyer ce format, et d'exemple pour écrire le
connecteur d'une marque réelle. AUCUN protocole propriétaire n'est supposé ici (ni inventé) : les adaptateurs de
marques s'écrivent avec la documentation du fabricant, sur du matériel réel (décision ouverte, voir la doc).

Format (POST /api/v1/attendance/ingest/) :
    {"device_now": "2026-03-02T08:00:05+03:00",          # optionnel : heure du terminal, mesure la dérive
     "time_basis": "utc" | "local",                      # base des horodatages sans décalage
     "events": [{"user_id": "123",                       # identifiant DANS le terminal
                 "timestamp": "2026-03-02T08:00:00",     # ISO 8601 ou epoch
                 "direction": "in" | "out" | "unknown",
                 "method": "card" | "pin" | "fingerprint" | "face" | ... ,
                 "event_id": "optionnel"}]}
Les champs inconnus sont IGNORÉS ; aucune donnée biométrique n'est acceptée (voir engine.sanitizer).
"""
from __future__ import annotations

from typing import Any

from .base import (
    DIRECTIONS, MAX_EVENTS_PER_BATCH, METHODS, TIME_BASES, Connector, MalformedPayload, NormalizedPunch, ParsedBatch,
)
from .registry import register

MAX_USER_ID = 64


class GenericJsonConnector(Connector):
    vendor = "generic_json"
    label = "JSON générique (protocole de référence)"
    models = ("*",)
    supports_push = True
    supports_pull = False

    def parse(self, payload: Any) -> ParsedBatch:
        if not isinstance(payload, dict):
            raise MalformedPayload("la charge utile doit être un objet JSON")
        events = payload.get("events")
        if not isinstance(events, list):
            raise MalformedPayload("« events » doit être une liste")
        if len(events) > MAX_EVENTS_PER_BATCH:
            raise MalformedPayload(f"trop d'événements ({len(events)} > {MAX_EVENTS_PER_BATCH})")
        basis = payload.get("time_basis", "utc")
        if basis not in TIME_BASES:
            raise MalformedPayload("time_basis doit être « utc » ou « local »")
        device_now = payload.get("device_now")
        if device_now is not None and not isinstance(device_now, (str, int)):
            raise MalformedPayload("device_now invalide")

        punches, invalid = [], []
        for index, item in enumerate(events):
            result = self._item(item)
            if isinstance(result, str):
                invalid.append((index, result))
            else:
                punches.append(result)
        return ParsedBatch(tuple(punches), basis, None if device_now is None else str(device_now), tuple(invalid))

    @staticmethod
    def _item(item: Any) -> NormalizedPunch | str:
        if not isinstance(item, dict):
            return "not_an_object"
        user = item.get("user_id")
        if isinstance(user, bool) or not isinstance(user, (str, int)) or not str(user).strip():
            return "user_id_missing"
        user = str(user).strip()
        if len(user) > MAX_USER_ID:
            return "user_id_too_long"
        if item.get("timestamp") in (None, ""):
            return "timestamp_missing"
        direction = item.get("direction", "unknown")
        if direction not in DIRECTIONS:
            return "direction_invalid"
        method = item.get("method", "unknown")
        if method not in METHODS:
            return "method_invalid"
        event_id = item.get("event_id")
        return NormalizedPunch(
            terminal_user_id=user, timestamp=str(item["timestamp"]), direction=direction, method=method,
            device_event_id=None if event_id is None else str(event_id)[:64],
        )


register(GenericJsonConnector())
