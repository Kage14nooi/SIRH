"""Opérations : synchronisation (pull) et reprise sur erreur, terminaux muets, rétention ; confidentialité (politique, consentements).
Horloge figée au 2 mars 2026, 18:00 UTC. Aucune valeur légale ici : les durées sont des valeurs de TEST."""
import json
from datetime import datetime, timedelta, timezone

import pytest
from django.db import IntegrityError, connection, transaction
from django.test import override_settings

from apps.attendance import device_services, privacy, retention, sync
from apps.attendance.models import (
    AttendanceAnomaly, AttendanceCorrection, AttendanceEvent, AttendancePolicy, BiometricConsent, DailyAttendance, Device, RawPunch,
)
from apps.core.exceptions import DomainError
from apps.core.models import OutboxEvent
from apps.core.tenant_context import tenant_context
from apps.tenants import services as tenant_services

from .conftest import body_of, ev, iso

UTC = timezone.utc
CIDR = ["10.20.0.0/16"]


class FakeHttp:
    """Transport injecté : aucune requête réseau réelle."""

    def __init__(self, *responses):
        self.responses, self.calls = list(responses), []

    def __call__(self, url, headers, timeout):
        self.calls.append((url, headers))
        item = self.responses.pop(0) if len(self.responses) > 1 else self.responses[0]
        if isinstance(item, Exception):
            raise item
        return item


def ok(*events, cursor="c1"):
    return 200, json.dumps({"time_basis": "utc", "events": list(events), "next_cursor": cursor}).encode()


@pytest.fixture
def puller(att, clock):
    with override_settings(ATTENDANCE_PULL_ALLOWED_CIDRS=CIDR):
        device, _ = att.register(vendor="generic_http_pull", transport="pull", config={"base_url": "http://10.20.0.5/api"},
                                 pull_credential="jeton-du-terminal")
        att.map_user(device, "42", 1001)
        yield device


def reload(device):
    return Device.unscoped.get(pk=device.pk)


# ------------------------------------------------------------------------------------------ Pull

def test_pull_sync_ingests_advances_the_cursor_and_replays_are_harmless(att, puller):
    http = FakeHttp(ok(ev(ts=iso(h=5), direction="in"), ev(ts=iso(h=14), direction="out"), cursor="c2"))
    with att.T():
        result = sync.sync_device(Device.objects.get(pk=puller.pk), http=http)
        assert result.accepted == 2 and AttendanceEvent.objects.count() == 2
        d = Device.objects.get(pk=puller.pk)
        assert d.sync_cursor == {"since": "c2"} and d.last_sync_at == att.clock.current and d.consecutive_failures == 0
        assert http.calls[0][0].endswith("/punches?since=") and http.calls[0][1]["Authorization"] == "Bearer jeton-du-terminal"
        again = sync.sync_device(Device.objects.get(pk=puller.pk), http=http)  # le terminal renvoie les mêmes données
        assert (again.accepted, again.duplicates) == (0, 2) and AttendanceEvent.objects.count() == 2
        assert http.calls[1][0].endswith("since=c2")


def test_failures_back_off_exponentially_alert_after_five_and_recover(att, puller):
    http = FakeHttp((503, b"DONNEE-PERSONNELLE"))
    with att.T():
        for expected_minutes, n in ((2, 1), (4, 2), (8, 3), (16, 4)):
            assert sync.sync_device(Device.objects.get(pk=puller.pk), http=http) is None
            d = Device.objects.get(pk=puller.pk)
            assert d.consecutive_failures == n and d.next_sync_at == att.clock.current + timedelta(minutes=expected_minutes)
            assert "DONNEE-PERSONNELLE" not in d.last_error  # le corps de la réponse n'est jamais conservé
        assert not AttendanceAnomaly.objects.filter(kind="sync_failed").exists()
        sync.sync_device(Device.objects.get(pk=puller.pk), http=http)
        assert AttendanceAnomaly.objects.get(kind="sync_failed").severity == "error"
        sync.sync_device(Device.objects.get(pk=puller.pk), http=FakeHttp(ok(ev(ts=iso(h=5)))))
        d = Device.objects.get(pk=puller.pk)
        assert (d.consecutive_failures, d.next_sync_at, d.last_error) == (0, None, "")


def test_the_ssrf_guard_runs_before_every_request(att, puller):
    http = FakeHttp(ok())
    Device.unscoped.filter(pk=puller.pk).update(config={"base_url": "http://169.254.169.254/latest/"})  # configuration altérée
    with att.T():
        assert sync.sync_device(Device.objects.get(pk=puller.pk), http=http) is None
        assert http.calls == [] and "TargetNotAllowed" in Device.objects.get(pk=puller.pk).last_error


def test_a_pull_response_carrying_biometric_data_is_refused_and_counts_as_a_failure(att, puller):
    http = FakeHttp(ok(ev(ts=iso(h=5), face_image="x"), cursor="c9"))
    with att.T():
        assert sync.sync_device(Device.objects.get(pk=puller.pk), http=http) is None
        d = Device.objects.get(pk=puller.pk)
        assert d.consecutive_failures == 1 and d.sync_cursor is None and AttendanceEvent.objects.count() == 0
        assert AttendanceAnomaly.objects.filter(kind="biometric_payload_rejected").exists()


def test_due_sync_isolates_failures_and_respects_backoff_and_transport(att, puller, terminal):
    good_http = FakeHttp(ok(ev(ts=iso(h=5))))
    with override_settings(ATTENDANCE_PULL_ALLOWED_CIDRS=CIDR):
        other, _ = att.register(vendor="generic_http_pull", transport="pull", config={"base_url": "http://10.20.0.6/api"})
    att.map_user(other, "42", 1001)
    boom = FakeHttp(ConnectionError("réseau"))
    responses = {"10.20.0.5": good_http, "10.20.0.6": boom}

    def router(url, headers, timeout):
        return next(h for host, h in responses.items() if host in url)(url, headers, timeout)

    summary = sync.sync_due_devices(http=router)
    assert summary == {"synced": 1, "failed": 1}                       # un terminal en panne ne bloque pas l'autre
    assert AttendanceEvent.unscoped.filter(device_id=puller.id).count() == 1
    failed = Device.unscoped.get(pk=other.pk)
    assert failed.consecutive_failures == 1 and failed.next_sync_at > att.clock.current  # l'imprévu aussi est tracé et retardé
    assert sync.sync_due_devices(http=router) == {"synced": 1, "failed": 0}  # le fautif attend son retard ; l'autre repasse


def test_manual_sync_is_refused_for_push_devices(att, terminal):
    r = att.client_for(att.admin).post(f"/api/v1/attendance/devices/{terminal.device.public_id}/sync/")
    assert r.status_code == 400 and r.data["code"] == "attendance.unsupported_transport"


# ------------------------------------------------------------------------------------------ Terminaux muets

def test_silent_devices_are_detected_once_per_day(att, clock, terminal):  # clock AVANT terminal : created_at figé
    assert sync.detect_silent_devices(now=clock.current) == 0  # créé à l'instant : pas muet
    later = clock.current + timedelta(minutes=121)
    assert sync.detect_silent_devices(now=later) == 1
    assert sync.detect_silent_devices(now=later + timedelta(minutes=5)) == 0  # une seule alerte par jour
    with att.T():
        assert AttendanceAnomaly.objects.get(kind="device_silent").severity == "error"


def test_a_device_that_reports_regularly_is_never_silent(att, clock, terminal):
    terminal.post(body_of(ev(ts=iso(h=5))))
    assert sync.detect_silent_devices(now=clock.current + timedelta(minutes=60)) == 0


# ------------------------------------------------------------------------------------------ Politique

def test_defaults_are_conservative_technical_and_without_any_legal_value(att, clock):
    with att.T():
        p = privacy.get_policy(att.establishment)
        assert p.biometric_allowed is False and p.biometric_methods == [] and p.retention_days is None
        assert p.biometric_consent_required is True and p.on_privacy_violation == "flag"


def test_enabling_biometrics_requires_the_legal_basis_and_the_assessment_to_be_referenced(att):
    with att.T():
        for fields in (dict(), dict(biometric_legal_basis_ref="CTR-1"), dict(biometric_assessment_ref="AIPD-1")):
            with pytest.raises(DomainError) as err:
                privacy.update_policy(actor=att.admin, establishment=att.establishment, biometric_allowed=True,
                                      biometric_methods=["fingerprint"], **fields)
            assert err.value.get_codes() == "attendance.biometric_needs_references"
        with pytest.raises(DomainError, match="au moins un moyen"):
            privacy.update_policy(actor=att.admin, establishment=att.establishment, biometric_allowed=True,
                                  biometric_legal_basis_ref="CTR-1", biometric_assessment_ref="AIPD-1")
        with pytest.raises(DomainError):
            privacy.update_policy(actor=att.admin, establishment=att.establishment, biometric_methods=["card"])  # pas biométrique
        with pytest.raises(DomainError):
            privacy.update_policy(actor=att.admin, establishment=att.establishment, retention_days=0)
        with pytest.raises(DomainError):
            privacy.update_policy(actor=att.admin, establishment=att.establishment, secret_field=1)
        assert privacy.get_policy(att.establishment).biometric_allowed is False  # rien n'a été activé


def test_the_database_refuses_biometrics_without_references_even_by_direct_sql(att):
    with att.T():
        policy = privacy.get_policy(att.establishment)
    with pytest.raises(IntegrityError), transaction.atomic():
        AttendancePolicy.unscoped.filter(pk=policy.pk).update(biometric_allowed=True)


def test_policy_changes_are_audited_with_before_and_after(att):
    with att.T():
        privacy.update_policy(actor=att.admin, establishment=att.establishment, retention_days=90)
        event = OutboxEvent.objects.filter(event_type="attendance.policy.updated").latest("id")
        assert event.payload["changes"]["retention_days"] == ["None", "90"]


def test_policy_api_needs_the_manage_permission_and_is_scoped_to_the_tenant(att, make_company, make_user, grant, api):
    url = f"/api/v1/attendance/policies/{att.establishment.public_id}/"
    assert att.client_for(att.reader).get(url).status_code == 200
    assert att.client_for(att.reader).put(url, {"retention_days": 30}, format="json").status_code == 403
    assert att.client_for(att.admin).put(url, {"retention_days": 30}, format="json").data["retention_days"] == 30
    assert att.client_for(att.admin).put(url, {"biometric_allowed": True}, format="json").status_code == 400
    other = make_company()
    user = make_user()
    from apps.attendance import permissions as ap

    grant(user, other, [ap.POLICY_MANAGE, ap.DEVICE_READ])
    assert api(user, other).get(url).status_code == 400  # l'établissement d'un autre tenant n'existe pas pour lui


# ------------------------------------------------------------------------------------------ Consentements

def test_consent_lifecycle_and_validation(att):
    with att.T():
        c = privacy.record_consent(actor=att.admin, employee_ref=1001, method="face", evidence_ref="DOC-1")
        with pytest.raises(DomainError, match="actif"):
            privacy.record_consent(actor=att.admin, employee_ref=1001, method="face", evidence_ref="DOC-2")
        with pytest.raises(DomainError):
            privacy.record_consent(actor=att.admin, employee_ref=1001, method="card", evidence_ref="DOC-3")  # pas biométrique
        with pytest.raises(DomainError, match="justificatif"):
            privacy.record_consent(actor=att.admin, employee_ref=1002, method="face", evidence_ref="  ")
        privacy.withdraw_consent(actor=att.admin, consent=c)
        with pytest.raises(DomainError):
            privacy.withdraw_consent(actor=att.admin, consent=c)
        assert privacy.record_consent(actor=att.admin, employee_ref=1001, method="face", evidence_ref="DOC-4").id != c.id  # nouveau après retrait


def test_consent_api_is_restricted_and_isolated(att, make_company, make_user, grant, api):
    client = att.client_for(att.admin)
    made = client.post("/api/v1/attendance/consents/", {"employee_ref": 5, "method": "fingerprint", "evidence_ref": "DOC-9"}, format="json")
    assert made.status_code == 201 and made.data["withdrawn_at"] is None
    assert att.client_for(att.reader).get("/api/v1/attendance/consents/").status_code == 403
    assert client.post(f"/api/v1/attendance/consents/{made.data['id']}/withdraw/").data["withdrawn_at"]
    other = make_company()
    user = make_user()
    from apps.attendance import permissions as ap

    grant(user, other, [ap.CONSENT_MANAGE])
    evil = api(user, other)
    assert evil.get("/api/v1/attendance/consents/").data["count"] == 0
    assert evil.post(f"/api/v1/attendance/consents/{made.data['id']}/withdraw/").status_code == 404


# ------------------------------------------------------------------------------------------ Rétention

def seed_old_and_new(att, terminal, clock):
    clock.set(datetime(2026, 1, 1, 18, 0, tzinfo=UTC))  # le terminal envoie ses pointages de janvier EN janvier
    terminal.post(body_of(ev(ts=iso(day=1, month=1, h=5), direction="in"), ev(ts=iso(day=1, month=1, h=14), direction="out")))
    clock.set(datetime(2026, 3, 2, 18, 0, tzinfo=UTC))  # ~60 jours plus tard
    terminal.post(body_of(ev(ts=iso(day=2, h=5), direction="in"), ev(ts=iso(day=2, h=14), direction="out")))                    # récents


def test_retention_purges_only_data_older_than_the_policy_and_only_for_that_establishment(att, clock, terminal):
    seed_old_and_new(att, terminal, clock)
    with att.T():
        other_est = tenant_services.create_establishment(code="B2", name="Annexe")
        privacy.update_policy(actor=att.admin, establishment=att.establishment, retention_days=30)
        assert AttendanceEvent.objects.count() == 4 and RawPunch.objects.count() == 4
    report = retention.purge_expired(now=clock.current + timedelta(days=0))
    assert report[att.establishment.id]["events"] == 2 and report[att.establishment.id]["raw"] == 2
    with att.T():
        assert list(AttendanceEvent.objects.values_list("occurred_at__month", flat=True)) == [3, 3]  # seuls les récents restent
        assert DailyAttendance.objects.get().work_date.month == 3
        assert other_est.id not in report  # pas de politique de rétention : rien n'est purgé


def test_without_a_retention_value_nothing_is_ever_purged(att, clock, terminal):
    seed_old_and_new(att, terminal, clock)
    assert retention.purge_expired(now=clock.current + timedelta(days=3650)) == {}
    with att.T():
        assert AttendanceEvent.objects.count() == 4


def test_retention_is_audited_with_counts_only_and_never_touches_other_tenants(att, clock, terminal, make_company):
    seed_old_and_new(att, terminal, clock)
    other = make_company()
    with att.T():
        privacy.update_policy(actor=att.admin, establishment=att.establishment, retention_days=30)
    retention.purge_expired(now=clock.current)
    with att.T():
        event = OutboxEvent.objects.filter(event_type="attendance.retention.purged").latest("id")
        assert set(event.payload["changes"]) == {"cutoff", "events", "raw", "corrections", "daily", "anomalies"}
        assert all(isinstance(v, (int, str)) for v in event.payload["changes"].values())  # des nombres : jamais le contenu
    with tenant_context(other.id):
        assert AttendanceEvent.objects.count() == 0


def test_retention_purges_decided_corrections_and_resolved_anomalies_but_keeps_pending_and_open_ones(att, clock, terminal):
    terminal.post(body_of(ev(ts=iso(day=1, month=1, h=5), direction="in")))
    with att.T():
        privacy.update_policy(actor=att.admin, establishment=att.establishment, retention_days=30)
        old = datetime(2026, 1, 1, 6, 0, tzinfo=UTC)
        c_done = AttendanceCorrection.objects.create(establishment=att.establishment, employee_ref=1001, kind="add_event", occurred_at=old,
                                                     direction="out", reason="r", requested_by=att.admin)
        c_open = AttendanceCorrection.objects.create(establishment=att.establishment, employee_ref=1001, kind="add_event", occurred_at=old,
                                                     direction="out", reason="r2", requested_by=att.admin)
        AttendanceCorrection.unscoped.filter(pk__in=[c_done.pk, c_open.pk]).late_bind(created_at=old)
        # décision posée en dernier : une correction décidée est figée (trigger MySQL), pending -> approved reste permis
        AttendanceCorrection.unscoped.filter(pk=c_done.pk).late_bind(status="approved", decided_by_id=att.approver.pk)
        AttendanceAnomaly.objects.update(created_at=old)
    retention.purge_expired(now=clock.current)
    with att.T():
        assert not AttendanceCorrection.objects.filter(pk=c_done.pk).exists() and AttendanceCorrection.objects.filter(pk=c_open.pk).exists()
        assert AttendanceAnomaly.objects.filter(status="open").exists()  # une anomalie ouverte n'est jamais purgée
