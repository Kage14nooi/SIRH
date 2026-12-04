"""Normalisation des horodatages : tout est stocké en UTC, affiché dans le fuseau de l'établissement.

Un terminal envoie soit un instant absolu (epoch, ISO avec décalage), soit une heure LOCALE sans décalage. Le second cas
est le piège : une heure locale peut ne pas exister (passage à l'heure d'été) ou exister deux fois (retour à l'heure
d'hiver). On ne devine pas en silence : on choisit une règle déterministe ET on marque l'événement (`flags`).
"""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

UTC = timezone.utc
MIN_YEAR, MAX_YEAR = 2000, 2100  # garde-fou : un horodatage hors de cette plage est une erreur du terminal


class InvalidTimestamp(ValueError):
    pass


def zone(name: str) -> ZoneInfo:
    try:
        return ZoneInfo(name)
    except (ZoneInfoNotFoundError, ValueError, OSError) as exc:
        raise InvalidTimestamp(f"fuseau inconnu : {name!r}") from exc


def parse_timestamp(raw, basis: str, tz_name: str) -> tuple[datetime, tuple[str, ...]]:
    """Retourne (instant UTC, drapeaux). `basis` : "utc" ou "local" (appliqué aux horodatages SANS décalage)."""
    if isinstance(raw, bool) or raw is None:
        raise InvalidTimestamp("horodatage absent")
    text = str(raw).strip()
    if not text:
        raise InvalidTimestamp("horodatage vide")

    if text.isdigit():  # epoch : instant absolu, la base ne s'applique pas
        value = int(text)
        if len(text) >= 13:  # millisecondes
            value //= 1000
        try:
            result = datetime.fromtimestamp(value, UTC)
        except (OverflowError, OSError, ValueError) as exc:
            raise InvalidTimestamp("epoch hors plage") from exc
        return _check(result), ()

    try:
        parsed = datetime.fromisoformat(text)
    except ValueError as exc:
        raise InvalidTimestamp(f"format d'horodatage invalide : {text[:40]!r}") from exc

    if parsed.tzinfo is not None:  # décalage explicite : instant absolu
        return _check(parsed.astimezone(UTC)), ()

    if basis == "utc":
        return _check(parsed.replace(tzinfo=UTC)), ("assumed_utc",)
    if basis != "local":
        raise InvalidTimestamp(f"base de temps inconnue : {basis!r}")

    tz = zone(tz_name)
    first, second = parsed.replace(tzinfo=tz, fold=0), parsed.replace(tzinfo=tz, fold=1)
    instant = first.astimezone(UTC)
    if instant.astimezone(tz).replace(tzinfo=None) != parsed:
        # Passage à l'heure d'été : l'heure n'existe pas (l'aller-retour ne retombe pas sur la valeur d'origine).
        # À tester EN PREMIER : zoneinfo donne aussi deux décalages différents pour une heure située dans le trou.
        return _check(instant), ("nonexistent_local_time",)
    if first.utcoffset() != second.utcoffset():
        # Retour à l'heure d'hiver : l'heure existe deux fois. Règle : première occurrence, marquée.
        return _check(instant), ("ambiguous_local_time",)
    return _check(instant), ()


def _check(value: datetime) -> datetime:
    if not MIN_YEAR <= value.year <= MAX_YEAR:
        raise InvalidTimestamp("horodatage hors de la plage plausible")
    return value


def work_date(occurred_at: datetime, tz_name: str, cutoff: time = time(0, 0)) -> date:
    """Jour de travail d'un événement : heure LOCALE moins l'heure de coupure.
    Coupure 00:00 = jour civil. Un service de nuit (22:00 → 06:00) exige une coupure en milieu de journée (ex. 12:00),
    sinon l'arrivée et le départ tombent sur deux jours et produisent des anomalies."""
    local = occurred_at.astimezone(zone(tz_name))
    return (local - timedelta(hours=cutoff.hour, minutes=cutoff.minute, seconds=cutoff.second)).date()
