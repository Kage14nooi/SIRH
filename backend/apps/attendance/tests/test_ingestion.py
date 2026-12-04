"""Ingestion : normalisation, déduplication, fuseaux, dérive d'horloge, retard, anomalies, confidentialité, immutabilité.
Horloge figée au 2 mars 2026 à 18:00 UTC (21:00 à Madagascar)."""
import json
from datetime import date, datetime, timedelta, timezone

import pytest
from rest_framework.test import APIClient

from apps.attendance import privacy
from apps.attendance.models import (
    AttendanceAnomaly, AttendanceEvent, DailyAttendance, Immutable, RawPunch,
)
from apps.core.models import OutboxEvent

from .conftest import body_of, ev, iso

UTC = timezone.utc
DAY = date(2026, 3, 2)


def kinds():
    return sorted(AttendanceAnomaly.objects.values_list("kind", flat=True))


@pytest.fixture
def t(att, terminal, clock):
    """Terminal actif + horloge figée ; les requêtes s'exécutent dans le contexte du tenant pour les assertions."""
    return terminal


# ------------------------------------------------------------------------------------------ Cas nominal

def test_normal_day_is_stored_normalised_and_presence_is_computed(att, t):
    r = t.post(body_of(ev(ts=iso(h=5), direction="in"), ev(ts=iso(h=14), direction="out")))
    assert r.json() == {**r.json(), "received": 2, "accepted": 2, "duplicates": 0, "rejected": 0}
    with att.T():
        events = list(AttendanceEvent.objects.order_by("occurred_at"))
        assert [e.employee_ref for e in events] == [1001, 1001] and events[0].occurred_at == datetime(2026, 3, 2, 5, 0, tzinfo=UTC)
        assert all(e.raw_id and e.device_id == t.device.id and e.received_at == att.clock.current for e in events)
        daily = DailyAttendance.objects.get(employee_ref=1001, work_date=DAY)
        assert daily.worked_seconds == 9 * 3600 and daily.is_complete and not daily.has_anomaly
        assert daily.first_in == events[0].occurred_at and daily.last_out == events[1].occurred_at
        assert AttendanceAnomaly.objects.count() == 0
    t.device.refresh_from_db()
    assert t.device.last_seen_at == att.clock.current


def test_local_time_basis_uses_the_device_timezone(att, t):
    t.post(body_of(ev(ts="2026-03-02T08:00:00", direction="in"), ev(ts="2026-03-02T17:00:00", direction="out"), basis="local"))
    with att.T():
        assert DailyAttendance.objects.get(employee_ref=1001).worked_seconds == 9 * 3600
        assert AttendanceEvent.objects.order_by("occurred_at").first().occurred_at == datetime(2026, 3, 2, 5, 0, tzinfo=UTC)


def test_work_date_follows_local_time_not_utc(att, t):
    t.post(body_of(ev(ts=iso(h=22, m=30, day=1), direction="in"), ev(ts=iso(h=23, m=30, day=1), direction="out")))  # 01:30–02:30 le 2, à Madagascar
    with att.T():
        assert DailyAttendance.objects.get().work_date == DAY


# ------------------------------------------------------------------------------------------ Déduplication

def test_replaying_a_batch_creates_no_duplicates_and_keeps_an_audit_trail(att, t):
    payload = body_of(ev(ts=iso(h=5), direction="in"), ev(ts=iso(h=14), direction="out"))
    assert t.post(payload).json()["accepted"] == 2
    second = t.post(payload).json()  # même contenu, autre nonce : rejeu d'un lot par un terminal incertain
    assert (second["accepted"], second["duplicates"]) == (0, 2)
    with att.T():
        assert AttendanceEvent.objects.count() == 2
        assert sorted(RawPunch.objects.values_list("status", flat=True)) == ["accepted"] * 2 + ["duplicate"] * 2
        assert DailyAttendance.objects.get().worked_seconds == 9 * 3600  # le calcul n'a pas doublé


def test_dedup_key_ignores_the_verification_method_but_not_the_direction(att, t):
    t.post(body_of(ev(ts=iso(h=5), direction="in", method="card")))
    again = t.post(body_of(ev(ts=iso(h=5), direction="in", method="pin"))).json()
    assert again["duplicates"] == 1
    opposite = t.post(body_of(ev(ts=iso(h=5), direction="out"))).json()
    assert opposite["accepted"] == 1
    with att.T():
        assert AttendanceEvent.objects.count() == 2


def test_duplicates_are_detected_inside_one_batch_and_across_devices_independently(att, t):
    r = t.post(body_of(ev(ts=iso(h=5)), ev(ts=iso(h=5)))).json()
    assert (r["accepted"], r["duplicates"]) == (1, 1)
    other, other_secret = att.register()
    att.map_user(other, "42", 1001)
    assert att.post(other, other_secret, body_of(ev(ts=iso(h=5)))).json()["accepted"] == 1  # autre terminal : fait distinct


# ------------------------------------------------------------------------------------------ Éléments invalides, projection

def test_invalid_items_are_rejected_individually_without_losing_valid_ones(att, t):
    r = t.post(body_of(ev(ts=iso(h=5)), {"user_id": "7"}, ev(ts="pas-une-date"), ev(direction="sideways"))).json()
    assert (r["accepted"], r["rejected"]) == (1, 3)
    with att.T():
        reasons = sorted(RawPunch.objects.filter(status="rejected").values_list("reject_reason", flat=True))
        assert reasons == ["direction_invalid", "invalid_timestamp", "timestamp_missing"]
        assert AttendanceEvent.objects.count() == 1


def test_raw_journal_keeps_only_whitelisted_fields(att, t):
    t.post(body_of(ev(ts=iso(h=5), note="bonjour", badge_serial="XYZ-123", event_id="seq-9")))
    with att.T():
        raw = RawPunch.objects.get()
        assert set(raw.payload) == {"user_id", "timestamp", "direction", "method", "event_id"}
        assert "bonjour" not in json.dumps(raw.payload) and raw.payload["event_id"] == "seq-9"


# ------------------------------------------------------------------------------------------ Mapping et rattachement tardif

def test_unknown_terminal_ids_raise_one_anomaly_and_are_attached_when_mapped_later(att, t):
    t.post(body_of(ev(user="99", ts=iso(h=5), direction="in"), ev(user="99", ts=iso(h=14), direction="out"), ev(user="99", ts=iso(h=15), direction="in")))
    with att.T():
        assert AttendanceEvent.objects.filter(employee_ref__isnull=True).count() == 3
        assert kinds() == ["unmapped_user"] and AttendanceAnomaly.objects.get().status == "open"  # UNE anomalie, pas trois
        assert not DailyAttendance.objects.exists()
    att.map_user(t.device, "99", 2002)
    with att.T():
        assert AttendanceEvent.objects.filter(employee_ref=2002).count() == 3
        assert DailyAttendance.objects.get(employee_ref=2002).worked_seconds == 9 * 3600
        anomaly = AttendanceAnomaly.objects.get(kind="unmapped_user")
        assert anomaly.status == "resolved"
        assert "missing_out" in kinds()  # la dernière entrée de 15:00 n'a pas de sortie : détecté par le recalcul


def test_a_mapping_cannot_be_silently_replaced(att, t):
    from apps.attendance import device_services
    from apps.core.exceptions import DomainError

    with att.T(), pytest.raises(DomainError):
        device_services.map_user(actor=att.admin, device=t.device, terminal_user_id="42", employee_ref=5555)


# ------------------------------------------------------------------------------------------ Horloges, retard, futur

def test_events_in_the_future_are_rejected_within_a_small_tolerance(att, t):
    r = t.post(body_of(ev(ts=iso(h=18, m=3)), ev(ts=iso(h=21)))).json()  # +3 min (toléré, 5 min), +3 h (refusé)
    assert (r["accepted"], r["rejected"]) == (1, 1)
    with att.T():
        assert "future_event" in kinds() and RawPunch.objects.get(status="rejected").reject_reason == "future_event"


def test_late_events_from_an_offline_terminal_are_accepted_marked_and_signalled_once(att, t):
    t.post(body_of(ev(ts=iso(day=26, month=2, h=8)), ev(ts=iso(day=26, month=2, h=9), direction="out")))  # 4+ jours plus tôt
    with att.T():
        assert all("late" in e.flags for e in AttendanceEvent.objects.all()) and AttendanceEvent.objects.count() == 2
        assert kinds() == ["late_event"]  # une alerte par terminal et par jour de réception


def test_clock_drift_is_measured_and_signalled_but_hours_are_never_silently_corrected(att, t):
    t.post(body_of(ev(ts=iso(h=5), direction="in"), ev(ts=iso(h=14), direction="out"), device_now=iso(h=17, m=43, s=20)))  # retard : 1000 s
    t.device.refresh_from_db()
    assert t.device.clock_offset_seconds == 1000
    with att.T():
        assert kinds() == ["clock_skew"] and set(AttendanceEvent.objects.values_list("clock_skew_seconds", flat=True)) == {1000}
        assert AttendanceEvent.objects.order_by("occurred_at").first().occurred_at == datetime(2026, 3, 2, 5, 0, tzinfo=UTC)  # heure d'origine conservée


def test_small_clock_drift_within_tolerance_raises_nothing(att, t):
    t.post(body_of(ev(ts=iso(h=5), direction="in"), ev(ts=iso(h=14), direction="out"), device_now=iso(h=17, m=59, s=30)))
    with att.T():
        assert AttendanceAnomaly.objects.count() == 0


def test_dst_edge_cases_are_flagged_with_a_deterministic_rule(att, clock):
    clock.set(datetime(2026, 11, 1, 12, 0, tzinfo=UTC))
    device, secret = att.register(timezone_name="Europe/Paris")
    att.map_user(device, "42", 1001)
    att.post(device, secret, body_of(ev(ts="2026-03-29T02:30:00", direction="in"), ev(ts="2026-10-25T02:30:00", direction="out"), basis="local"))
    with att.T():
        flags = [set(e.flags) for e in AttendanceEvent.objects.all()]
        assert any("nonexistent_local_time" in f for f in flags) and any("ambiguous_local_time" in f for f in flags)
        assert set(kinds()) >= {"nonexistent_local_time", "ambiguous_local_time"}


# ------------------------------------------------------------------------------------------ Biométrie : refus de charge utile

def test_a_payload_carrying_biometric_data_is_refused_whole_and_stores_nothing(att, t):
    secret_value = "GABARIT-SECRET-" + "Q" * 40
    r = t.post(body_of(ev(ts=iso(h=5)), ev(ts=iso(h=6), fingerprint_template=secret_value)))
    assert r.status_code == 422 and r.json()["code"] == "attendance.biometric_payload_rejected"
    assert "fingerprint_template" in str(r.json()["details"]) and secret_value not in r.content.decode()
    with att.T():
        assert AttendanceEvent.objects.count() == 0 and RawPunch.objects.count() == 0  # même l'événement propre : lot refusé
        anomaly = AttendanceAnomaly.objects.get(kind="biometric_payload_rejected")
        assert anomaly.severity == "error" and anomaly.details == {"fields": ["events[].fingerprint_template"]}
        dump = json.dumps(list(AttendanceAnomaly.objects.values("details"))) + json.dumps(list(OutboxEvent.objects.values("payload")), default=str)
        assert secret_value not in dump  # jamais la valeur, nulle part (anomalie, outbox, audit)


@pytest.mark.parametrize("extra", [{"photo": "x"}, {"face_image": "x"}, {"note": "A" * 400}, {"enroll": {"finger": 1}}])
def test_other_biometric_or_oversized_fields_are_refused(att, t, extra):
    assert t.post(body_of(ev(**extra))).status_code == 422


def test_fingerprint_as_a_method_label_is_legitimate(att, t):
    assert t.post(body_of(ev(ts=iso(h=5), method="fingerprint"))).status_code == 200  # libellé du moyen, pas une donnée


# ------------------------------------------------------------------------------------------ Politique de confidentialité

def test_biometric_methods_are_flagged_by_default_because_the_policy_has_not_enabled_them(att, t):
    t.post(body_of(ev(ts=iso(h=5), method="fingerprint")))
    with att.T():
        event = AttendanceEvent.objects.get()
        assert "biometric_not_allowed" in event.flags and "biometric_not_allowed" in kinds()


def test_reject_mode_refuses_biometric_events_the_policy_does_not_allow(att, t):
    with att.T():
        privacy.update_policy(actor=att.admin, establishment=att.establishment, on_privacy_violation="reject")
    r = t.post(body_of(ev(ts=iso(h=5), method="face"), ev(ts=iso(h=6), method="card"))).json()
    assert (r["accepted"], r["rejected"]) == (1, 1)
    with att.T():
        assert AttendanceEvent.objects.get().verification_method == "card"
        assert RawPunch.objects.get(status="rejected").reject_reason == "biometric_not_allowed"


def test_allowed_biometrics_still_require_consent_and_withdrawal_is_not_retroactive(att, t, clock):
    with att.T():
        privacy.update_policy(actor=att.admin, establishment=att.establishment, biometric_allowed=True, biometric_methods=["fingerprint"],
                              biometric_legal_basis_ref="CTR-2026-14", biometric_assessment_ref="AIPD-2026-03")
    t.post(body_of(ev(ts=iso(h=5), method="fingerprint")))
    with att.T():
        assert "biometric_consent_missing" in AttendanceEvent.objects.get().flags
        consent = privacy.record_consent(actor=att.admin, employee_ref=1001, method="fingerprint", evidence_ref="DOC-77",
                                         granted_at=clock.current - timedelta(days=1))
    t.post(body_of(ev(ts=iso(h=6), method="fingerprint", direction="out")))
    clock.advance(hours=1)
    with att.T():
        assert AttendanceEvent.objects.get(occurred_at=datetime(2026, 3, 2, 6, 0, tzinfo=UTC)).flags == []  # consentement actif : conforme
        privacy.withdraw_consent(actor=att.admin, consent=consent)
    clock.advance(minutes=5)
    t.post(body_of(ev(ts="2026-03-02T19:00:00Z", method="fingerprint")))
    with att.T():
        assert "biometric_consent_missing" in AttendanceEvent.objects.get(occurred_at=datetime(2026, 3, 2, 19, 0, tzinfo=UTC)).flags
        assert AttendanceEvent.objects.get(occurred_at=datetime(2026, 3, 2, 6, 0, tzinfo=UTC)).flags == []  # le passé reste valide


def test_a_biometric_method_outside_the_authorised_list_is_flagged(att, t):
    with att.T():
        privacy.update_policy(actor=att.admin, establishment=att.establishment, biometric_allowed=True, biometric_methods=["fingerprint"],
                              biometric_legal_basis_ref="CTR-1", biometric_assessment_ref="AIPD-1", biometric_consent_required=False)
    t.post(body_of(ev(ts=iso(h=5), method="face")))
    with att.T():
        assert "biometric_method_not_allowed" in AttendanceEvent.objects.get().flags


# ------------------------------------------------------------------------------------------ Atomicité

def test_a_failure_in_the_middle_of_a_batch_rolls_everything_back_and_a_retry_succeeds(att, t, monkeypatch):
    from apps.attendance import presence_service

    original = presence_service.recompute_day
    monkeypatch.setattr(presence_service, "recompute_day", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("panne")))
    payload = body_of(ev(ts=iso(h=5), direction="in"), ev(ts=iso(h=14), direction="out"))
    assert t.post(payload, client=APIClient(raise_request_exception=False)).status_code == 500
    with att.T():
        assert AttendanceEvent.objects.count() == 0 and RawPunch.objects.count() == 0  # tout ou rien
    monkeypatch.setattr(presence_service, "recompute_day", original)
    assert t.post(payload).json()["accepted"] == 2  # le terminal rejoue : aucune perte, aucun doublon


# ------------------------------------------------------------------------------------------ Immutabilité (niveau ORM)

def test_events_and_raw_journal_are_immutable_facts(att, t):
    t.post(body_of(ev(ts=iso(h=5), user="99")))
    with att.T():
        event = AttendanceEvent.objects.get()
        event.occurred_at += timedelta(hours=1)
        with pytest.raises(Immutable):
            event.save()
        with pytest.raises(Immutable):
            event.delete()
        with pytest.raises(Immutable):
            AttendanceEvent.objects.all().update(direction="out")
        with pytest.raises(Immutable):
            AttendanceEvent.objects.all().delete()
        with pytest.raises(Immutable):
            AttendanceEvent.unscoped.all().update(direction="out")
        raw = RawPunch.objects.get()
        raw.payload = {}
        with pytest.raises(Immutable):
            raw.save()
        with pytest.raises(Immutable):
            raw.delete()
        with pytest.raises(Immutable):
            RawPunch.objects.all().delete()


def test_only_the_controlled_transitions_are_allowed_on_an_event(att, t):
    t.post(body_of(ev(ts=iso(h=5), user="99")))
    with att.T():
        event = AttendanceEvent.objects.get()
        event.employee_ref = 7
        event.save()  # NULL -> valeur : permis (rattachement tardif)
        event.employee_ref = 8
        with pytest.raises(Immutable):
            event.save()  # valeur -> autre valeur : refusé
