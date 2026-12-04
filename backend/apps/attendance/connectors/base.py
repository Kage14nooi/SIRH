"""Contrat des connecteurs de pointeuses. Un connecteur traduit le protocole d'UN fabricant vers un format normalisé ;
tout le reste (authentification, déduplication, fuseaux, présences, anomalies) est commun et ne le connaît pas.

Ajouter une marque ou un modèle = écrire UNE classe `Connector` et l'enregistrer. Rien d'autre ne change.
Les connecteurs sont PURS : pas de Django, pas de base ; ils reçoivent des données, rendent des données.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, ClassVar

DIRECTIONS = ("in", "out", "unknown")
# Moyens de vérification. Les trois ou cinq premiers sont BIOMÉTRIQUES : le rapprochement a lieu sur le terminal, le SIRH
# ne reçoit que le libellé du moyen utilisé, jamais de donnée biométrique.
BIOMETRIC_METHODS = ("fingerprint", "face", "palm", "iris", "voice")
OTHER_METHODS = ("card", "pin", "qr", "manual", "unknown")
METHODS = BIOMETRIC_METHODS + OTHER_METHODS
TIME_BASES = ("utc", "local")
MAX_EVENTS_PER_BATCH = 500


class ConnectorError(Exception):
    """Erreur de connecteur (protocole, réseau). Le message ne contient jamais de donnée personnelle."""


class MalformedPayload(ConnectorError):
    pass


@dataclass(frozen=True)
class NormalizedPunch:
    terminal_user_id: str      # identifiant du salarié DANS le terminal (pas encore l'employé du SIRH)
    timestamp: str             # tel que rapporté : ISO 8601 ou epoch ; converti en UTC plus loin
    direction: str = "unknown"
    method: str = "unknown"
    device_event_id: str | None = None  # numéro de séquence du terminal, s'il existe


@dataclass(frozen=True)
class ParsedBatch:
    punches: tuple[NormalizedPunch, ...]
    time_basis: str = "utc"            # base des horodatages SANS décalage
    device_now: str | None = None      # heure courante du terminal : sert à mesurer sa dérive d'horloge
    invalid: tuple[tuple[int, str], ...] = ()  # (position, code) des éléments inexploitables


@dataclass(frozen=True)
class FetchResult:
    payload: Any
    next_cursor: dict | None = None


# Fonction HTTP injectable (tests, durcissement) : (url, headers, timeout) -> (statut, corps).
HttpGet = Callable[[str, dict, float], tuple[int, bytes]]


class Connector:
    """Classe de base. Les attributs de classe décrivent ce que le connecteur sait faire."""

    vendor: ClassVar[str]
    label: ClassVar[str]
    models: ClassVar[tuple[str, ...]] = ("*",)  # modèles supportés ; « * » = tous (protocole commun à la marque)
    supports_push: ClassVar[bool] = False
    supports_pull: ClassVar[bool] = False
    config_keys: ClassVar[tuple[str, ...]] = ()  # clés NON secrètes autorisées dans Device.config

    def parse(self, payload: Any) -> ParsedBatch:  # pragma: no cover - contrat
        raise NotImplementedError

    def fetch(self, config: dict, credential: str | None, cursor: dict | None, http: HttpGet) -> FetchResult:  # pragma: no cover
        raise ConnectorError(f"{self.vendor}: l'interrogation (pull) n'est pas supportée")

    def validate_config(self, config: dict) -> list[str]:
        unknown = sorted(set(config) - set(self.config_keys))
        return [f"clé de configuration inconnue : {k}" for k in unknown]
