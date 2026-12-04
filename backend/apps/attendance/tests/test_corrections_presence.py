"""Corrections manuelles tracées (quatre yeux) et calcul de présence persistant. Horloge figée au 2 mars 2026, 18:00 UTC."""
from datetime import date, datetime, timedelta, timezone

import pytest
from django.db import IntegrityError, transaction

from apps.attendance import corrections, presence_service, privacy
from apps.attendance import permissions as ap
from apps.attendance.errors import InvalidState, SeparationOfDuties
from apps.attendance.models import (
    AttendanceAnomaly, AttendanceCorrection, AttendanceEvent, DailyAttendance, Immutable,
)
from apps.core.exceptions import DomainError
from apps.core.models import OutboxEvent

from .conftest import body_of, ev, iso

UTC = timezone.utc
DAY = date(2026, 3, 2)
BASE = "/api/v1/attendance"


@pytest.fixture
def t(att, terminal, clock):
    return terminal


@pytest.fixture
def both(att, make_user, grant):
    """Quelqu'un qui détient la demande ET l'approbation : le contrôle repose sur la personne, pas seulement sur la permission."""
    user = make_user()
    grant(user, att.company, [ap.CORRECTION_REQUEST, ap.CORRECTION_APPROVE, ap.EVENT_READ, ap.PRESENCE_READ, ap.ANOMALY_READ])
    return user


def day_row():
    return DailyAttendance.objects.filter(employee_ref=1001, work_date=DAY).first()


def add_out(att, actor, hour=14):
    return corrections.request_correction(actor=actor, kind="add_event", employee_ref=1001, establishment=att.establishment,
                                          occurred_at=datetime(2026, 3, 2, hour, 0, tzinfo=UTC), direction="out", reason="Oubli de badgeage en sortie")


# ------------------------------------------------------------------------------------------ Ajout d'un pointage

def test_an_approved_added_event_completes_the_day_and_resolves_the_anomaly_automatically(att, t):
    t.post(body_of(ev(ts=iso(h=5), direction="in")))
    with att.T():
        assert not day_row().is_complete and AttendanceAnomaly.objects.get(kind="missing_out").status == "open"
        correction = add_out(att, att.admin)
        assert correction.status == "pending" and day_row().worked_seconds == 0  # une demande n'a AUCUN effet
        decided = corrections.decide(actor=att.approver, correction=correction, approve=True, note="Confirmé par le responsable")
        assert decided.status == "approved" and decided.decided_by_id == att.approver.id
        manual = AttendanceEvent.objects.get(pk=decided.resulting_event_id)
        assert (manual.source, manual.verification_method, manual.device_id, manual.flags) == ("manual", "manual", None, ["manual"])
        assert day_row().worked_seconds == 9 * 3600 and day_row().is_complete and not day_row().has_anomaly
        anomaly = AttendanceAnomaly.objects.get(kind="missing_out")
        assert anomaly.status == "resolved" and "automatiquement" in anomaly.resolution_note


def test_rejected_corrections_change_nothing(att, t):
    t.post(body_of(ev(ts=iso(h=5), direction="in")))
    with att.T():
        c = corrections.decide(actor=att.approver, correction=add_out(att, att.admin), approve=False, note="Pas justifié")
        assert c.status == "rejected" and c.resulting_event_id is None
        assert day_row().worked_seconds == 0 and AttendanceEvent.objects.filter(source="manual").count() == 0


def test_validation_of_add_requests(att, t):
    with att.T():
        base = dict(actor=att.admin, kind="add_event", employee_ref=1001, establishment=att.establishment, reason="x")
        with pytest.raises(DomainError):
            corrections.request_correction(**base, occurred_at=datetime(2026, 3, 2, 14, 0), direction="out")      # sans fuseau
        with pytest.raises(DomainError, match="futur"):
            corrections.request_correction(**base, occurred_at=datetime(2026, 3, 3, 14, 0, tzinfo=UTC), direction="out")
        with pytest.raises(DomainError):
            corrections.request_correction(**base, occurred_at=datetime(2026, 3, 2, 14, 0, tzinfo=UTC), direction="unknown")
        with pytest.raises(DomainError, match="motif"):
            corrections.request_correction(**{**base, "reason": "  "}, occurred_at=datetime(2026, 3, 2, 14, 0, tzinfo=UTC), direction="out")


# ------------------------------------------------------------------------------------------ Annulation

def test_voiding_an_event_removes_it_from_presence_without_deleting_it(att, t):
    t.post(body_of(ev(ts=iso(h=5), direction="in"), ev(ts=iso(h=14), direction="out"), ev(ts=iso(h=15), direction="in")))
    with att.T():
        assert day_row().worked_seconds == 9 * 3600 and AttendanceAnomaly.objects.filter(kind="missing_out").exists()
        wrong = AttendanceEvent.objects.get(occurred_at=datetime(2026, 3, 2, 15, 0, tzinfo=UTC))
        c = corrections.request_correction(actor=att.admin, kind="void_event", employee_ref=None, reason="Badgeage par erreur", target_event=wrong)
        corrections.decide(actor=att.approver, correction=c, approve=True)
        wrong.refresh_from_db()
        assert wrong.voided_correction_id == c.id and AttendanceEvent.objects.filter(pk=wrong.pk).exists()  # annulé, jamais supprimé
        assert day_row().is_complete and AttendanceAnomaly.objects.get(kind="missing_out").status == "resolved"


def test_void_validation_double_void_pending_duplicate_and_unmapped(att, t):
    t.post(body_of(ev(ts=iso(h=5)), ev(user="99", ts=iso(h=6))))
    with att.T():
        mapped = AttendanceEvent.objects.get(employee_ref=1001)
        orphan = AttendanceEvent.objects.get(terminal_user_id="99")
        with pytest.raises(DomainError, match="aucun salarié"):
            corrections.request_correction(actor=att.admin, kind="void_event", employee_ref=None, reason="x", target_event=orphan)
        first = corrections.request_correction(actor=att.admin, kind="void_event", employee_ref=None, reason="x", target_event=mapped)
        with pytest.raises(InvalidState, match="en attente"):
            corrections.request_correction(actor=att.admin, kind="void_event", employee_ref=None, reason="y", target_event=mapped)
        corrections.decide(actor=att.approver, correction=first, approve=True)
        mapped.refresh_from_db()
        with pytest.raises(InvalidState, match="déjà annulé"):
            corrections.request_correction(actor=att.admin, kind="void_event", employee_ref=None, reason="z", target_event=mapped)


# ------------------------------------------------------------------------------------------ Quatre yeux

def test_the_requester_cannot_decide_even_when_holding_both_permissions(att, t, both):
    t.post(body_of(ev(ts=iso(h=5), direction="in")))
    with att.T():
        c = add_out(att, both)
        with pytest.raises(SeparationOfDuties):
            corrections.decide(actor=both, correction=c, approve=True)
        with pytest.raises(SeparationOfDuties):
            corrections.decide(actor=both, correction=c, approve=False)
        assert AttendanceCorrection.objects.get(pk=c.pk).status == "pending"


def test_four_eyes_is_enforced_by_the_database_too(att, t, both):
    with att.T():
        c = add_out(att, both)
        with pytest.raises(IntegrityError), transaction.atomic():
            from django.db import connection  # SQL direct : contourne volontairement la garde ORM

            with connection.cursor() as cursor:
                cursor.execute("UPDATE attendance_correction SET decided_by_id = requested_by_id WHERE id = %s", [c.id])


def test_a_decided_correction_is_frozen_and_cannot_be_decided_twice(att, t):
    t.post(body_of(ev(ts=iso(h=5), direction="in")))
    with att.T():
        c = corrections.decide(actor=att.approver, correction=add_out(att, att.admin), approve=True)
        c.decision_note = "réécrit après coup"
        with pytest.raises(Immutable):
            c.save()
        with pytest.raises(Immutable):
            c.delete()
        with pytest.raises(Immutable):
            AttendanceCorrection.objects.all().update(reason="x")
        with pytest.raises(InvalidState):
            corrections.decide(actor=att.approver, correction=c, approve=False)


def test_every_step_is_traced_with_who_when_why_and_the_resulting_event(att, t):
    t.post(body_of(ev(ts=iso(h=5), direction="in")))
    with att.T():
        c = corrections.decide(actor=att.approver, correction=add_out(att, att.admin), approve=True, note="OK")
        row = AttendanceCorrection.objects.get(pk=c.pk)
        assert (row.requested_by_id, row.decided_by_id, row.reason, row.decision_note) == (att.admin.id, att.approver.id, "Oubli de badgeage en sortie", "OK")
        assert row.decided_at and row.resulting_event_id and row.created_at
        types = set(OutboxEvent.objects.filter(company_id=att.company.id).values_list("event_type", flat=True))
        assert {"attendance.correction.requested", "attendance.correction.approved"} <= types


# ------------------------------------------------------------------------------------------ API

def test_correction_workflow_through_the_api_with_permissions_and_isolation(att, t, make_company, make_user, grant, api):
    t.post(body_of(ev(ts=iso(h=5), direction="in")))
    asker, decider = att.client_for(att.admin), att.client_for(att.approver)
    created = asker.post(f"{BASE}/corrections/", {"kind": "add_event", "employee_ref": 1001, "establishment": str(att.establishment.public_id),
                                                  "occurred_at": iso(h=14), "direction": "out", "reason": "Oubli"}, format="json")
    assert created.status_code == 201 and created.data["status"] == "pending"
    cid = created.data["id"]
    assert asker.post(f"{BASE}/corrections/{cid}/approve/").status_code == 403           # demandeur sans permission d'approuver
    assert decider.post(f"{BASE}/corrections/{cid}/approve/").data["status"] == "approved"
    assert decider.post(f"{BASE}/corrections/{cid}/approve/").status_code == 409         # déjà décidée

    intruder = make_user()
    other = make_company()
    grant(intruder, other, [ap.CORRECTION_APPROVE, ap.CORRECTION_REQUEST, ap.EVENT_READ])
    evil = api(intruder, other)
    assert evil.post(f"{BASE}/corrections/{cid}/approve/").status_code == 404
    assert evil.post(f"{BASE}/corrections/", {"kind": "void_event", "target_event": AttendanceEvent.unscoped.first().id, "reason": "x"}, format="json").status_code == 404


def test_api_requires_the_right_permission_for_each_step(att, t):
    request = {"kind": "void_event", "target_event": 1, "reason": "x"}
    assert att.client_for(att.reader).post(f"{BASE}/corrections/", request, format="json").status_code == 403
    assert att.client_for(att.approver).post(f"{BASE}/corrections/", request, format="json").status_code == 403  # approuver ≠ demander


# ------------------------------------------------------------------------------------------ Présence persistante

def test_recompute_is_idempotent_and_replayable(att, t):
    t.post(body_of(ev(ts=iso(h=5), direction="in"), ev(ts=iso(h=14), direction="out")))
    with att.T():
        first = DailyAttendance.objects.get()
        again = presence_service.recompute_day(1001, DAY)
        assert DailyAttendance.objects.count() == 1 and again.pk == first.pk
        assert (again.worked_seconds, again.intervals, again.is_complete) == (first.worked_seconds, first.intervals, first.is_complete)
        presence_service.recompute_day(1001, DAY)
        assert AttendanceAnomaly.objects.count() == 0  # pas de doublon d'anomalies


def test_recompute_of_a_day_without_events_removes_the_derived_row(att, t):
    t.post(body_of(ev(ts=iso(h=5), direction="in"), ev(ts=iso(h=14), direction="out")))
    with att.T():
        for event in list(AttendanceEvent.objects.all()):
            c = corrections.request_correction(actor=att.admin, kind="void_event", employee_ref=None, reason="x", target_event=event)
            corrections.decide(actor=att.approver, correction=c, approve=True)
        assert day_row() is None  # donnée dérivée : aucune ligne fantôme


def test_night_shift_needs_a_midday_cutoff_otherwise_it_splits_across_two_days(att, t):
    shift = body_of(ev(ts=iso(day=1, h=19), direction="in"), ev(ts=iso(day=2, h=3), direction="out"))  # 22:00 -> 06:00 locale (1er -> 2 mars)
    t.post(shift)
    with att.T():
        assert {r.work_date for r in DailyAttendance.objects.all()} == {date(2026, 3, 1), DAY}  # coupure 00:00 : deux jours
        assert {"missing_out", "orphan_out"} <= set(AttendanceAnomaly.objects.values_list("kind", flat=True))
        privacy.update_policy(actor=att.admin, establishment=att.establishment, workday_cutoff="12:00:00")
        for day in (date(2026, 3, 1), DAY):
            presence_service.recompute_day(1001, day)
        row = DailyAttendance.objects.get()
        assert row.work_date == date(2026, 3, 1) and row.worked_seconds == 8 * 3600 and row.is_complete
        assert not AttendanceAnomaly.objects.filter(status="open").exists()


def test_events_from_two_devices_of_the_same_employee_combine_into_one_day(att, t):
    other, other_secret = att.register()
    att.map_user(other, "77", 1001)
    t.post(body_of(ev(ts=iso(h=5), direction="in")))
    att.post(other, other_secret, body_of(ev(user="77", ts=iso(h=14), direction="out")))
    with att.T():
        assert DailyAttendance.objects.get(employee_ref=1001).worked_seconds == 9 * 3600


def test_presence_and_events_endpoints_filter_and_hide_voided_by_default(att, t):
    t.post(body_of(ev(ts=iso(h=5), direction="in"), ev(ts=iso(h=14), direction="out"), ev(ts=iso(h=15), direction="in")))
    with att.T():
        wrong = AttendanceEvent.objects.get(occurred_at=datetime(2026, 3, 2, 15, 0, tzinfo=UTC))
        corrections.decide(actor=att.approver, correction=corrections.request_correction(
            actor=att.admin, kind="void_event", employee_ref=None, reason="x", target_event=wrong), approve=True)
    client = att.client_for(att.admin)
    assert client.get(f"{BASE}/events/").data["count"] == 2
    assert client.get(f"{BASE}/events/?include_voided=true").data["count"] == 3
    assert client.get(f"{BASE}/events/?employee_ref=9999").data["count"] == 0
    assert client.get(f"{BASE}/events/?date_from=2026-03-02T10:00:00Z").data["count"] == 1
    rows = client.get(f"{BASE}/presence/?employee_ref=1001&date_from=2026-03-02&date_to=2026-03-02").data["results"]
    assert len(rows) == 1 and rows[0]["worked_seconds"] == 9 * 3600 and rows[0]["is_complete"]
    assert client.get(f"{BASE}/presence/?is_complete=false").data["count"] == 0
