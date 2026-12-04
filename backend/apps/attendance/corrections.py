"""Corrections manuelles TRACÉES. Jamais d'édition en place d'un pointage : on AJOUTE un pointage manuel ou on ANNULE un
pointage, par une demande décidée par une AUTRE personne. Chaque étape est journalisée (outbox → audit) ; la demande, le
décideur, le motif et l'événement résultant restent consultables. (À terme, l'approbation passera par le moteur de
workflows de la phase 3 ; ce mécanisme à deux étapes en est l'équivalent minimal.)"""
from __future__ import annotations

import hashlib
from datetime import timedelta

from django.db import transaction
from django.utils import timezone

from apps.core import events
from apps.core.exceptions import DomainError

from . import presence_service
from .errors import InvalidState, SeparationOfDuties
from .models import AttendanceCorrection, AttendanceEvent
from .privacy import get_policy


@transaction.atomic
def request_correction(*, actor, kind: str, employee_ref: int | None, reason: str, establishment=None, occurred_at=None,
                       direction: str = "", target_event: AttendanceEvent | None = None) -> AttendanceCorrection:
    if not reason.strip():
        raise DomainError("Un motif est requis.", code="attendance.reason_required")
    if kind == "add_event":
        if establishment is None or occurred_at is None or direction not in ("in", "out") or employee_ref is None:
            raise DomainError("add_event exige établissement, salarié, horodatage et sens (in/out).", code="attendance.invalid_correction")
        if occurred_at.tzinfo is None:
            raise DomainError("L'horodatage doit porter un fuseau (UTC ou décalage).", code="attendance.invalid_correction")
        if occurred_at > timezone.now() + timedelta(seconds=get_policy(establishment).future_tolerance_seconds):
            raise DomainError("Impossible d'ajouter un pointage dans le futur.", code="attendance.future_event")
    elif kind == "void_event":
        if target_event is None:
            raise DomainError("void_event exige un pointage cible.", code="attendance.invalid_correction")
        if target_event.voided_correction_id is not None:
            raise InvalidState("Ce pointage est déjà annulé.")
        if target_event.employee_ref is None:
            raise DomainError("Ce pointage n'est rattaché à aucun salarié : associez d'abord l'identifiant du terminal.",
                              code="attendance.unmapped_event")
        establishment, employee_ref = target_event.establishment, target_event.employee_ref
        if AttendanceCorrection.objects.filter(target_event=target_event, status="pending").exists():
            raise InvalidState("Une demande d'annulation est déjà en attente pour ce pointage.")
    else:
        raise DomainError("Type de correction inconnu.", code="attendance.invalid_correction")
    correction = AttendanceCorrection.objects.create(
        establishment=establishment, employee_ref=employee_ref, kind=kind, target_event=target_event,
        occurred_at=occurred_at, direction=direction, reason=reason.strip()[:500], requested_by=actor,
    )
    events.publish("attendance.correction.requested", aggregate_type="attendance_correction", aggregate_id=correction.id,
                   changes={"kind": kind, "employee_ref": employee_ref})
    return correction


@transaction.atomic
def decide(*, actor, correction: AttendanceCorrection, approve: bool, note: str = "") -> AttendanceCorrection:
    correction = AttendanceCorrection.objects.select_for_update().get(pk=correction.pk)
    if correction.status != "pending":
        raise InvalidState("Cette correction est déjà décidée.")
    if actor.id == correction.requested_by_id:
        raise SeparationOfDuties()

    day = None
    if approve:
        if correction.kind == "add_event":
            event = AttendanceEvent.objects.create(
                establishment=correction.establishment, device=None, raw=None, terminal_user_id="manual",
                employee_ref=correction.employee_ref, occurred_at=correction.occurred_at, received_at=timezone.now(),
                direction=correction.direction, verification_method="manual", source="manual",
                dedup_key=hashlib.sha256(f"manual|{correction.public_id}".encode()).hexdigest(), flags=["manual"],
            )
            correction.resulting_event = event
        else:
            event = AttendanceEvent.objects.get(pk=correction.target_event_id)
            if event.voided_correction_id is not None:
                raise InvalidState("Ce pointage est déjà annulé.")
            event.voided_correction = correction
            event.save()  # transition autorisée : NULL -> correction
        day = presence_service.event_work_date(event)
    correction.status = "approved" if approve else "rejected"
    correction.decided_by, correction.decided_at = actor, timezone.now()
    correction.decision_note = note.strip()[:500]
    correction.save()
    if day is not None:
        presence_service.recompute_day(correction.employee_ref, day)
    events.publish(f"attendance.correction.{correction.status}", aggregate_type="attendance_correction",
                   aggregate_id=correction.id, changes={"kind": correction.kind, "employee_ref": correction.employee_ref})
    return correction
