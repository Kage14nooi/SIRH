"""Anomalies de pointage : création dédoublonnée (une même anomalie n'existe qu'une fois), traitement tracé."""
from __future__ import annotations

import hashlib

from django.db import transaction
from django.utils import timezone

from apps.core import events
from apps.core.exceptions import DomainError

from .models import AttendanceAnomaly

SEVERITY = {
    "missing_out": "warning", "orphan_out": "warning", "double_in": "warning", "unknown_direction": "warning",
    "long_shift": "info", "unmapped_user": "warning", "clock_skew": "warning", "late_event": "info",
    "future_event": "warning", "ambiguous_local_time": "info", "nonexistent_local_time": "info",
    "biometric_payload_rejected": "error", "biometric_not_allowed": "warning", "biometric_method_not_allowed": "warning",
    "biometric_consent_missing": "warning", "device_silent": "error", "sync_failed": "error",
}
PRESENCE_KINDS = ("missing_out", "orphan_out", "double_in", "unknown_direction", "long_shift")


def make_signature(*parts) -> str:
    return hashlib.sha256("|".join("" if p is None else str(p) for p in parts).encode()).hexdigest()


def raise_anomaly(kind: str, *, device=None, employee_ref=None, work_date=None, event=None, details=None, key_extra="") -> tuple[AttendanceAnomaly, bool]:
    """Crée l'anomalie si elle n'existe pas (même type, équipement, salarié, jour, clé). Une anomalie TRAITÉE n'est pas
    rouverte par une nouvelle détection identique : le traitement humain fait foi."""
    sig = make_signature(kind, device.id if device else None, employee_ref, work_date, key_extra)
    establishment = (device.establishment if device else None) or (event.establishment if event else None)
    return AttendanceAnomaly.objects.get_or_create(
        signature=sig,
        defaults=dict(kind=kind, severity=SEVERITY.get(kind, "warning"), device=device, employee_ref=employee_ref,
                      work_date=work_date, event=event, details=details or {}, establishment=establishment),
    )


@transaction.atomic
def resolve(*, actor, anomaly: AttendanceAnomaly, status: str, note: str) -> AttendanceAnomaly:
    if status not in ("resolved", "ignored"):
        raise DomainError("Statut invalide.", code="attendance.invalid_status")
    if anomaly.status != "open":
        raise DomainError("Cette anomalie est déjà traitée.", code="attendance.already_resolved")
    if not note.strip():
        raise DomainError("Une note est requise.", code="attendance.note_required")
    anomaly.status, anomaly.resolved_by, anomaly.resolved_at = status, actor, timezone.now()
    anomaly.resolution_note = note.strip()[:500]
    anomaly.save()
    events.publish("attendance.anomaly.resolved", aggregate_type="attendance_anomaly", aggregate_id=anomaly.id,
                   changes={"kind": anomaly.kind, "status": status})
    return anomaly
