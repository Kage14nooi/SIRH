"""Équipements : enregistrement, secrets, signature des requêtes, anti-rejeu, rotation, isolation."""
import json
import time
from datetime import timedelta

import pytest
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.attendance import device_auth, device_services
from apps.attendance.models import AttendanceEvent, Device, RawPunch

from .conftest import INGEST, body_of, ev, signed_headers

BASE = "/api/v1/attendance"


def failure_signature(response):
    data = dict(response.json())
    data.pop("request_id", None)
    return response.status_code, data


# ------------------------------------------------------------------------------------------ Enregistrement

def test_secret_is_shown_once_at_creation_and_never_again(att):
    client = att.client_for(att.admin)
    created = client.post(f"{BASE}/devices/", {"establishment": str(att.establishment.public_id), "name": "Entrée",
                                               "vendor": "generic_json", "model": "X1", "serial_number": "SN-A"}, format="json")
    assert created.status_code == 201 and len(created.data["secret"]) >= 40 and created.data["status"] == "pending"
    secret, device_id = created.data["secret"], created.data["id"]
    for response in (client.get(f"{BASE}/devices/{device_id}/"), client.get(f"{BASE}/devices/")):
        assert secret not in json.dumps(response.json()) and "secret" not in str(response.json()).replace("secret_version", "")
    device = Device.unscoped.get(public_id=device_id)
    assert secret.encode() not in bytes(device.secret_enc)  # chiffré au repos


def test_registration_validates_vendor_model_transport_config_timezone_and_unique_serial(att):
    client = att.client_for(att.admin)
    base = {"establishment": str(att.establishment.public_id), "name": "T", "vendor": "generic_json", "model": "X", "serial_number": "S1"}
    assert client.post(f"{BASE}/devices/", {**base, "vendor": "inconnu"}, format="json").data["code"] == "attendance.unknown_vendor"
    assert client.post(f"{BASE}/devices/", {**base, "transport": "pull"}, format="json").data["code"] == "attendance.unsupported_transport"
    assert client.post(f"{BASE}/devices/", {**base, "config": {"password": "x"}}, format="json").data["code"] == "attendance.invalid_config"
    assert client.post(f"{BASE}/devices/", {**base, "timezone": "Mars/Olympus"}, format="json").data["code"] == "attendance.invalid_timezone"
    assert client.post(f"{BASE}/devices/", base, format="json").status_code == 201
    assert client.post(f"{BASE}/devices/", base, format="json").data["code"] == "attendance.serial_taken"


def test_pull_registration_requires_a_network_explicitly_allowed(att):
    client = att.client_for(att.admin)
    body = {"establishment": str(att.establishment.public_id), "name": "P", "vendor": "generic_http_pull", "serial_number": "P1",
            "transport": "pull", "config": {"base_url": "http://10.20.0.5/api"}}
    assert client.post(f"{BASE}/devices/", body, format="json").data["code"] == "attendance.target_not_allowed"
    with override_settings(ATTENDANCE_PULL_ALLOWED_CIDRS=["10.20.0.0/16"]):
        assert client.post(f"{BASE}/devices/", body, format="json").status_code == 201
        body.update(serial_number="P2", config={"base_url": "http://127.0.0.1/api"})  # boucle locale : jamais
        assert client.post(f"{BASE}/devices/", body, format="json").data["code"] == "attendance.target_not_allowed"


# ------------------------------------------------------------------------------------------ Signature

def test_valid_signature_is_accepted_and_events_stored(att, terminal):
    r = terminal.post(body_of(ev()))
    assert r.status_code == 200 and r.json()["accepted"] == 1 and "server_time" in r.json()


def test_pending_and_disabled_devices_cannot_ingest(att):
    device, secret = att.register(activate=False)
    assert att.post(device, secret, body_of(ev())).status_code == 401
    with att.T():
        device_services.set_status(actor=att.admin, device=device, status="active")
    assert att.post(device, secret, body_of(ev())).status_code == 200
    with att.T():
        device_services.set_status(actor=att.admin, device=device, status="disabled")
    assert att.post(device, secret, body_of(ev(ts="2026-03-02T09:00:00Z"))).status_code == 401


def test_every_failure_returns_the_same_response_and_reveals_nothing(att, terminal):
    raw = json.dumps(body_of(ev())).encode()
    good = signed_headers(terminal.device, terminal.secret, raw)
    other_device, other_secret = att.register()
    cases = {
        "mauvaise_signature": {**good, "HTTP_X_SIGNATURE": "0" * 64},
        "secret_d_un_autre_terminal": signed_headers(terminal.device, other_secret, raw),
        "horloge_trop_ancienne": signed_headers(terminal.device, terminal.secret, raw, ts=int(time.time()) - 4000),
        "horloge_dans_le_futur": signed_headers(terminal.device, terminal.secret, raw, ts=int(time.time()) + 4000),
        "nonce_invalide": signed_headers(terminal.device, terminal.secret, raw, nonce="court"),
        "equipement_inconnu": {**good, "HTTP_X_DEVICE_ID": "00000000-0000-0000-0000-000000000000"},
        "identifiant_non_uuid": {**good, "HTTP_X_DEVICE_ID": "n'importe-quoi"},
        "signature_non_ascii": {**good, "HTTP_X_SIGNATURE": "é" * 64},
        "en_tetes_absents": {},
    }
    results = {}
    for name, headers in cases.items():
        r = APIClient().post(INGEST, data=raw, content_type="application/json", **headers)
        results[name] = failure_signature(r)
    assert len(set(map(str, results.values()))) == 1, results
    assert next(iter(results.values()))[0] == 401


def test_a_tampered_body_is_refused(att, terminal):
    original = json.dumps(body_of(ev(user="42", direction="in"))).encode()
    headers = signed_headers(terminal.device, terminal.secret, original)
    forged = json.dumps(body_of(ev(user="42", direction="out"))).encode()  # même signature, corps modifié en transit
    r = APIClient().post(INGEST, data=forged, content_type="application/json", **headers)
    assert r.status_code == 401


def test_replay_of_a_captured_request_is_refused(att, terminal):
    raw = json.dumps(body_of(ev())).encode()
    headers = signed_headers(terminal.device, terminal.secret, raw, nonce="nonce-unique-0001")
    assert APIClient().post(INGEST, data=raw, content_type="application/json", **headers).status_code == 200
    assert APIClient().post(INGEST, data=raw, content_type="application/json", **headers).status_code == 401  # même nonce


def test_an_invalid_request_cannot_burn_a_legitimate_nonce(att, terminal):
    raw = json.dumps(body_of(ev())).encode()
    forged = signed_headers(terminal.device, "autre-secret-que-celui-du-terminal-0000", raw, nonce="nonce-victime-0001")
    assert APIClient().post(INGEST, data=raw, content_type="application/json", **forged).status_code == 401
    real = signed_headers(terminal.device, terminal.secret, raw, nonce="nonce-victime-0001")
    assert APIClient().post(INGEST, data=raw, content_type="application/json", **real).status_code == 200


def test_one_device_secret_cannot_act_for_another_device(att):
    a, secret_a = att.register()
    b, _ = att.register()
    raw = json.dumps(body_of(ev())).encode()
    assert att.post(b, secret_a, None, raw=raw).status_code == 401


# ------------------------------------------------------------------------------------------ Rotation

def test_rotation_keeps_the_old_secret_for_the_grace_period_then_drops_it(att):
    device, old = att.register()
    with att.T():
        new = device_services.rotate_secret(actor=att.admin, device=device)
    assert new != old
    assert att.post(device, new, body_of(ev(ts="2026-03-02T08:00:00Z"))).status_code == 200
    assert att.post(device, old, body_of(ev(ts="2026-03-02T09:00:00Z"))).status_code == 200  # période de grâce
    Device.unscoped.filter(pk=device.pk).update(previous_secret_expires_at=timezone.now() - timedelta(seconds=1))
    assert att.post(device, old, body_of(ev(ts="2026-03-02T10:00:00Z"))).status_code == 401
    assert att.post(device, new, body_of(ev(ts="2026-03-02T11:00:00Z"))).status_code == 200


def test_rotation_through_the_api_returns_the_new_secret_once(att):
    device, old = att.register()
    r = att.client_for(att.admin).post(f"{BASE}/devices/{device.public_id}/rotate-secret/")
    assert r.status_code == 200 and r.data["secret"] != old and r.data["secret_version"] == 2
    assert "secret" not in att.client_for(att.admin).get(f"{BASE}/devices/{device.public_id}/").json()


def test_a_retired_device_can_never_authenticate_again(att):
    device, secret = att.register()
    with att.T():
        device_services.set_status(actor=att.admin, device=device, status="retired")
    device.refresh_from_db()
    assert bytes(device.secret_enc) == b"" and att.post(device, secret, body_of(ev())).status_code == 401
    with att.T(), pytest.raises(Exception):
        device_services.rotate_secret(actor=att.admin, device=device)


# ------------------------------------------------------------------------------------------ Limitation, corps, isolation

def test_authenticated_devices_are_rate_limited_individually(att):
    a, secret_a = att.register()
    b, secret_b = att.register()
    with override_settings(ATTENDANCE_DEVICE_RATE_PER_MINUTE=2):
        codes = [att.post(a, secret_a, body_of(ev(ts=f"2026-03-02T08:0{i}:00Z"))).status_code for i in range(4)]
        assert codes == [200, 200, 429, 429]
        assert att.post(b, secret_b, body_of(ev())).status_code == 200  # un autre terminal n'est pas pénalisé


def test_body_must_be_json_and_a_connector_rejects_malformed_structures(att, terminal):
    assert att.post(terminal.device, terminal.secret, None, raw=b"pas du json").status_code == 400
    r = terminal.post({"events": "x"})
    assert r.status_code == 400 and r.json()["code"] == "attendance.payload_invalid"
    assert terminal.post({"events": [ev()] * 501}).status_code == 400


def test_the_tenant_comes_from_the_device_never_from_a_caller_supplied_header(att, terminal, make_company):
    other = make_company()
    r = terminal.post(body_of(ev()), client=_with_company(other))
    assert r.status_code == 200
    with att.T():
        assert AttendanceEvent.objects.count() == 1
    from apps.core.tenant_context import tenant_context
    with tenant_context(other.id):
        assert AttendanceEvent.objects.count() == 0 and RawPunch.objects.count() == 0


def _with_company(company):
    client = APIClient()
    client.credentials(HTTP_X_COMPANY_ID=str(company.public_id))
    return client


def test_ingest_requires_no_session_and_ignores_csrf_but_not_the_signature(att):
    client = APIClient(enforce_csrf_checks=True)
    assert client.post(INGEST, data=b"{}", content_type="application/json").status_code == 401  # et non 403 CSRF
