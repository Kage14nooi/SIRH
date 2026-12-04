"""Calcul de présence PERSISTANT : recalcule un (salarié, jour) depuis les événements non annulés. Idempotent : le résultat
ne dépend que des événements et de la politique ; on peut le rejouer à tout moment (après correction, rattachement tardif…)."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone as dt_timezone

from django.db import transaction
from django.utils import timezone

from apps.tenants.models import Company

from . import anomalies
from .engine import presence as engine
from .engine.timezones import work_date as to_work_date
from .models import AttendanceAnomaly, AttendanceEvent, DailyAttendance
from .privacy import get_policy

UTC = dt_timezone.utc


def effective_timezone(device, establishment) -> str:
    """Fuseau de l'équipement, sinon de l'établissement, sinon de l'entreprise."""
    if device is not None and device.timezone:
        return device.timezone
    if establishment.timezone:
        return establishment.timezone
    return Company.objects.get(pk=establishment.company_id).timezone


def _cutoff(policy) -> time:
    value = policy.workday_cutoff
    return value if isinstance(value, time) else time.fromisoformat(str(value))


def event_work_date(event: AttendanceEvent, policy=None) -> date:
    policy = policy or get_policy(event.establishment)
    return to_work_date(event.occurred_at, effective_timezone(event.device, event.establishment), _cutoff(policy))


@transaction.atomic
def recompute_day(employee_ref: int, day: date) -> DailyAttendance | None:
    window = AttendanceEvent.objects.filter(
        employee_ref=employee_ref, voided_correction__isnull=True,
        occurred_at__gte=datetime.combine(day - timedelta(days=2), time.min, UTC),
        occurred_at__lt=datetime.combine(day + timedelta(days=3), time.min, UTC),
    ).select_related("device", "establishment").order_by("occurred_at", "id")

    policies: dict[int, object] = {}
    todays = []
    for ev in window:
        policy = policies.setdefault(ev.establishment_id, get_policy(ev.establishment))
        if event_work_date(ev, policy) == day:
            todays.append((ev, policy))

    if not todays:
        DailyAttendance.objects.filter(employee_ref=employee_ref, work_date=day).delete()
        _sync_anomalies(employee_ref, day, [], {})
        return None

    reference_policy = todays[0][1]  # un salarié pointant dans deux établissements : politique du premier pointage du jour
    result = engine.compute_day(
        [engine.Punch(ev.id, ev.occurred_at, ev.direction) for ev, _ in todays],
        engine.Params(reference_policy.min_gap_seconds, reference_policy.max_shift_hours * 3600, reference_policy.infer_direction),
    )
    by_id = {ev.id: ev for ev, _ in todays}
    keep = _sync_anomalies(employee_ref, day, result.findings, by_id)
    daily, _ = DailyAttendance.objects.update_or_create(
        employee_ref=employee_ref, work_date=day,
        defaults=dict(
            establishment=todays[0][0].establishment, first_in=result.first_in, last_out=result.last_out,
            worked_seconds=result.worked_seconds, event_count=result.event_count, is_complete=result.complete,
            has_anomaly=bool(keep), algorithm_version=engine.ALGORITHM_VERSION, computed_at=timezone.now(),
            intervals=[{"start": i.start.isoformat(), "end": i.end.isoformat(), "inferred": i.inferred} for i in result.intervals],
        ),
    )
    return daily


def _sync_anomalies(employee_ref: int, day: date, findings, by_id) -> set[str]:
    """Crée les anomalies du jour et résout AUTOMATIQUEMENT celles qui ne s'appliquent plus (ex. sortie ajoutée par correction)."""
    current: set[str] = set()
    for f in findings:
        anomaly, _ = anomalies.raise_anomaly(
            f.kind, employee_ref=employee_ref, work_date=day, event=by_id.get(f.event_id), details=f.detail,
            key_extra=str(f.event_id),
        )
        current.add(anomaly.signature)
    stale = AttendanceAnomaly.objects.filter(
        employee_ref=employee_ref, work_date=day, kind__in=anomalies.PRESENCE_KINDS, status="open"
    ).exclude(signature__in=current)
    stale.update(status="resolved", resolved_at=timezone.now(), resolution_note="Résolue automatiquement par recalcul.")
    return current
