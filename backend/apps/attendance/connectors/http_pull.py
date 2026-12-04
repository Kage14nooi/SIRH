"""Connecteur d'interrogation (pull) HTTP générique : le SIRH vient lire les pointages d'une passerelle/terminal.

Protocole supposé (de référence, à adapter par marque) : GET {base_url}/punches?since=<curseur> avec un jeton Bearer,
réponse = même JSON que `generic_json` + `next_cursor`. Aucun protocole propriétaire n'est supposé.
"""
from __future__ import annotations

import json
from urllib.parse import quote

from .base import Connector, ConnectorError, FetchResult, HttpGet
from .generic_json import GenericJsonConnector
from .registry import register

TIMEOUT_SECONDS = 15.0
MAX_RESPONSE_BYTES = 1_000_000


class GenericHttpPullConnector(GenericJsonConnector):
    vendor = "generic_http_pull"
    label = "HTTP interrogé (protocole de référence)"
    supports_push = False
    supports_pull = True
    config_keys = ("base_url",)

    def validate_config(self, config: dict) -> list[str]:
        problems = Connector.validate_config(self, config)
        if not str(config.get("base_url", "")).startswith(("http://", "https://")):
            problems.append("base_url (http ou https) requise")
        return problems

    def fetch(self, config: dict, credential: str | None, cursor: dict | None, http: HttpGet) -> FetchResult:
        since = quote(str((cursor or {}).get("since", "")), safe="")
        url = f"{str(config['base_url']).rstrip('/')}/punches?since={since}"
        headers = {"Accept": "application/json"}
        if credential:
            headers["Authorization"] = f"Bearer {credential}"
        status, body = http(url, headers, TIMEOUT_SECONDS)
        if status != 200:
            raise ConnectorError(f"réponse HTTP {status} du terminal")  # sans corps : pourrait contenir des données
        if len(body) > MAX_RESPONSE_BYTES:
            raise ConnectorError("réponse trop volumineuse")
        try:
            payload = json.loads(body)
        except ValueError as exc:
            raise ConnectorError("réponse non JSON") from exc
        next_cursor = payload.get("next_cursor") if isinstance(payload, dict) else None
        return FetchResult(payload, {"since": str(next_cursor)} if next_cursor is not None else cursor)


register(GenericHttpPullConnector())
