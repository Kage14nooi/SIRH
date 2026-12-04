"""Pipeline d'ingestion : charge utile → garde anti-biométrie → connecteur → normalisation (fuseaux) → déduplication →
politique de confidentialité → événements → anomalies → recalcul des présences.

Tolérances volontaires : un terminal hors ligne rejoue ses événements en retard et dans le désordre ; le même lot peut
arriver deux fois. Le système est IDEMPOTENT (clé de déduplication unique en base) et accepte le retard (marqué).
"""
from __future__ import annotations

import hashlib
import uuid
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone as dt_timezone

from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.core import events as outbox
from apps.core.exceptions import DomainError

from . import anomalies, presence_service, privacy
from .connectors import registry
from .connectors.base import ConnectorError, MalformedPayload, ParsedBatch
from .engine import sanitizer
from .engine.timezones import InvalidTimestamp, parse_timestamp
from .models import AttendanceAnomaly, AttendanceEvent, Device, DeviceUserMapping, RawPunch

UTC = dt_timezone.utc


class BiometricPayloadRejected(Exception):
    """La charge utile contient (ou ressemble à) une donnée biométrique : lot REFUSÉ, rien n'est stocké."""

    def __init__(self, fields):
        super().__init__("charge utile biométrique refusée")
        self.fields = fields


class PayloadInvalid(DomainError):
    status_code = 400
    default_code = "attendance.payload_invalid"
    default_detail = "Charge utile invalide."


@dataclass
class IngestResult:
    received: int = 0
    accepted: int = 0
    duplicates: int = 0
    rejected: int = 0


def dedup_key(device_id, terminal_user_id: str, occurred_at: datetime, direction: str) -> str:
    """Clé (équipement, identifiant terminal, horodatage UTC, sens). Le moyen de vérification n'en fait PAS partie :
    le même badgeage rapporté deux fois avec un moyen différent reste un doublon."""
    return hashlib.sha256(f"{device_id}|{terminal_user_id}|{occurred_at.astimezone(UTC).isoformat()}|{direction}".encode()).hexdigest()


def process_payload(device: Device, payload, *, received_at=None) -> IngestResult:
    """Point d'entrée vendor-neutre. Lève BiometricPayloadRejected / PayloadInvalid."""
    violations = sanitizer.find_violations(payload)
    if violations:
        # Anomalie journalisée AVEC les seuls NOMS de champs. Ni la valeur ni la charge ne sont conservées.
        anomalies.raise_anomaly(
            "biometric_payload_rejected", device=device, work_date=(received_at or timezone.now()).date(),
            details={"fields": violations}, key_extra=",".join(sorted(violations))[:200],
        )
        outbox.publish("attendance.biometric_payload_rejected", aggregate_type="device", aggregate_id=device.id,
                       changes={"fields": violations})
        raise BiometricPayloadRejected(violations)
    try:
        parsed = registry.get(device.vendor).parse(payload)
    except (MalformedPayload, KeyError, ConnectorError) as exc:
        raise PayloadInvalid(str(exc)[:200]) from exc
    return ingest_parsed(device, parsed, received_at=received_at or timezone.now(), batch_id=uuid.uuid4())


@transaction.atomic
def ingest_parsed(device: Device, parsed: ParsedBatch, *, received_at, batch_id) -> IngestResult:
    establishment = device.establishment
    policy = privacy.get_policy(establishment)
    tz_name = presence_service.effective_timezone(device, establishment)
    result = IngestResult(received=len(parsed.punches) + len(parsed.invalid))
    affected: set[tuple[int, object]] = set()
    mappings = {m.terminal_user_id: m.employee_ref for m in DeviceUserMapping.objects.filter(device=device)}
    today = received_at.date()

    # Dérive d'horloge : on la MESURE et on la signale ; on ne corrige jamais les heures en silence.
    skew = None
    if parsed.device_now:
        try:
            device_now, _ = parse_timestamp(parsed.device_now, parsed.time_basis, tz_name)
            skew = int((received_at - device_now).total_seconds())
            device.clock_offset_seconds = skew
            if abs(skew) > policy.clock_skew_tolerance_seconds:
                anomalies.raise_anomaly("clock_skew", device=device, work_date=today, details={"seconds": skew}, key_extra=str(today))
        except InvalidTimestamp:
            pass

    def reject(projection: dict, reason: str) -> None:
        RawPunch.objects.create(device=device, batch_id=batch_id, received_at=received_at, payload=projection,
                                payload_hash=_hash(device.id, projection), status="rejected", reject_reason=reason)
        result.rejected += 1

    for index, code in parsed.invalid:
        reject({"index": index}, code)

    for punch in parsed.punches:
        projection = {"user_id": punch.terminal_user_id, "timestamp": punch.timestamp, "direction": punch.direction,
                      "method": punch.method, "event_id": punch.device_event_id}
        try:
            occurred_at, tz_flags = parse_timestamp(punch.timestamp, parsed.time_basis, tz_name)
        except InvalidTimestamp:
            reject(projection, "invalid_timestamp")
            continue
        if occurred_at > received_at + timedelta(seconds=policy.future_tolerance_seconds):
            anomalies.raise_anomaly("future_event", device=device, work_date=today, key_extra=str(today))
            reject(projection, "future_event")
            continue

        flags = list(tz_flags)
        for f in tz_flags:
            if f in ("ambiguous_local_time", "nonexistent_local_time"):
                anomalies.raise_anomaly(f, device=device, work_date=today, key_extra=str(today))
        if received_at - occurred_at > timedelta(hours=policy.late_event_hours):
            flags.append("late")  # un terminal hors ligne peut légitimement rejouer : accepté, marqué
            anomalies.raise_anomaly("late_event", device=device, work_date=today, key_extra=str(today))

        employee_ref = mappings.get(punch.terminal_user_id)
        if employee_ref is None:
            anomalies.raise_anomaly("unmapped_user", device=device, key_extra=punch.terminal_user_id,
                                    details={"terminal_user_id": punch.terminal_user_id})

        violations = privacy.check_method(policy, punch.method, employee_ref, occurred_at)
        for violation in violations:
            anomalies.raise_anomaly(violation, device=device, employee_ref=employee_ref, key_extra=f"{punch.method}",
                                    details={"method": punch.method})
        if violations and policy.on_privacy_violation == "reject":
            reject(projection, violations[0])
            continue
        flags.extend(violations)

        key = dedup_key(device.id, punch.terminal_user_id, occurred_at, punch.direction)
        try:
            with transaction.atomic():  # point de sauvegarde : un doublon annule aussi le brut « accepté » créé juste avant
                raw = RawPunch.objects.create(device=device, batch_id=batch_id, received_at=received_at, payload=projection,
                                              payload_hash=_hash(device.id, projection), status="accepted")
                event = AttendanceEvent.objects.create(
                    establishment=establishment, device=device, raw=raw, terminal_user_id=punch.terminal_user_id,
                    employee_ref=employee_ref, occurred_at=occurred_at, received_at=received_at, clock_skew_seconds=skew,
                    direction=punch.direction, verification_method=punch.method, source="device", dedup_key=key, flags=flags,
                )
        except IntegrityError:
            RawPunch.objects.create(device=device, batch_id=batch_id, received_at=received_at, payload=projection,
                                    payload_hash=_hash(device.id, projection), status="duplicate")
            result.duplicates += 1
            continue
        result.accepted += 1
        if employee_ref is not None:
            affected.add((employee_ref, presence_service.event_work_date(event, policy)))

    device.last_seen_at = received_at
    device.save(update_fields=["last_seen_at", "clock_offset_seconds"])
    for employee_ref, day in affected:
        presence_service.recompute_day(employee_ref, day)
    return result


def bind_orphan_events(device: Device, terminal_user_id: str, employee_ref: int) -> int:
    """Rattache à un salarié les pointages déjà reçus d'un identifiant resté sans correspondance, puis recalcule
    les présences concernées et résout l'anomalie « identifiant inconnu »."""
    orphans = AttendanceEvent.objects.filter(device=device, terminal_user_id=terminal_user_id, employee_ref__isnull=True)
    events = list(orphans.select_related("device", "establishment"))
    days = {presence_service.event_work_date(e) for e in events}
    orphans.late_bind(employee_ref=employee_ref)  # seule porte autorisée : NULL -> salarié
    for day in days:
        presence_service.recompute_day(employee_ref, day)
    sig = anomalies.make_signature("unmapped_user", device.id, None, None, terminal_user_id)
    AttendanceAnomaly.objects.filter(signature=sig, status="open").update(
        status="resolved", resolved_at=timezone.now(), resolution_note="Résolue : identifiant associé à un salarié.")
    return len(events)


def _hash(device_id, projection: dict) -> str:
    return hashlib.sha256((str(device_id) + "|" + "|".join(f"{k}={projection[k]}" for k in sorted(projection))).encode()).hexdigest()
