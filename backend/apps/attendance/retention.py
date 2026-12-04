"""Rétention : purge des données de pointage plus anciennes que `AttendancePolicy.retention_days`.

AUCUNE durée par défaut : la durée est une décision de l'entreprise, à valider juridiquement par pays. Sans valeur
(NULL), rien n'est purgé automatiquement. La purge est tracée (nombre de lignes, jamais leur contenu).
Les références entre événements, corrections et journal brut sont sans contrainte en base : l'ordre de purge est libre."""
from __future__ import annotations

from datetime import timedelta

from django.utils import timezone

from apps.core import events
from apps.core.tenant_context import tenant_context

from .models import (
    AttendanceAnomaly, AttendanceCorrection, AttendanceEvent, AttendancePolicy, DailyAttendance, RawPunch,
)


def _delete(queryset) -> int:
    return queryset._raw_delete(queryset.db)  # suppression en SQL direct : contourne volontairement les gardes d'immuabilité


def purge_expired(*, now=None) -> dict[int, dict[str, int]]:
    now = now or timezone.now()
    report: dict[int, dict[str, int]] = {}
    for policy in list(AttendancePolicy.unscoped.filter(retention_days__isnull=False)):
        cutoff = now - timedelta(days=policy.retention_days)
        est = policy.establishment_id
        with tenant_context(policy.company_id):
            counts = {
                "events": _delete(AttendanceEvent.objects.filter(establishment_id=est, occurred_at__lt=cutoff)),
                "raw": _delete(RawPunch.objects.filter(device__establishment_id=est, received_at__lt=cutoff)),
                "corrections": _delete(AttendanceCorrection.objects.filter(establishment_id=est, created_at__lt=cutoff).exclude(status="pending")),
                "daily": _delete(DailyAttendance.objects.filter(establishment_id=est, work_date__lt=cutoff.date())),
                "anomalies": _delete(AttendanceAnomaly.objects.filter(establishment_id=est, created_at__lt=cutoff).exclude(status="open")),
            }
            report[est] = counts
            if any(counts.values()):
                events.publish("attendance.retention.purged", aggregate_type="attendance_policy", aggregate_id=policy.id,
                               changes={"cutoff": cutoff.isoformat(), **counts})
    return report
