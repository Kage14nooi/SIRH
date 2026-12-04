"""API du pointage : permissions, isolation inter-tenants (BOLA), 2FA sur les permissions sensibles, anomalies, associations."""
import pytest
from django.test import override_settings

from apps.attendance import permissions as ap
from apps.attendance.models import AttendanceAnomaly, AttendanceEvent, Device

from .conftest import body_of, ev, iso

BASE = "/api/v1/attendance"


@pytest.fixture
def t(att, terminal, clock):
    return terminal


# ------------------------------------------------------------------------------------------ Permissions

def endpoints(device_id, est_id):
    return [
        ("get", "/connectors/"), ("get", "/devices/"), ("post", "/devices/"), ("get", f"/devices/{device_id}/"),
        ("patch", f"/devices/{device_id}/"), ("post", f"/devices/{device_id}/activate/"), ("post", f"/devices/{device_id}/disable/"),
        ("post", f"/devices/{device_id}/retire/"), ("post", f"/devices/{device_id}/rotate-secret/"), ("post", f"/devices/{device_id}/sync/"),
        ("get", f"/devices/{device_id}/mappings/"), ("post", f"/devices/{device_id}/mappings/"),
        ("get", "/events/"), ("get", "/presence/"), ("get", "/anomalies/"), ("get", "/corrections/"), ("post", "/corrections/"),
        ("get", f"/policies/{est_id}/"), ("put", f"/policies/{est_id}/"), ("get", "/consents/"), ("post", "/consents/"),
    ]


def test_a_user_without_attendance_permissions_is_refused_everywhere(att, t, make_user, grant):
    nobody = make_user()
    grant(nobody, att.company, [])
    client = att.client_for(nobody)
    for method, path in endpoints(t.device.public_id, att.establishment.public_id):
        r = getattr(client, method)(f"{BASE}{path}", {}, format="json") if method != "get" else client.get(f"{BASE}{path}")
        assert r.status_code == 403, (method, path, r.status_code)


def test_read_only_device_role_cannot_see_personal_data_or_manage(att, t):
    reader = att.client_for(att.reader)  # DEVICE_READ seulement
    assert reader.get(f"{BASE}/devices/").status_code == 200 and reader.get(f"{BASE}/connectors/").status_code == 200
    for path in ("/events/", "/presence/", "/anomalies/", "/corrections/", "/consents/"):
        assert reader.get(f"{BASE}{path}").status_code == 403, path
    assert reader.post(f"{BASE}/devices/{t.device.public_id}/rotate-secret/").status_code == 403
    assert reader.patch(f"{BASE}/devices/{t.device.public_id}/", {"name": "x"}, format="json").status_code == 403


def test_anonymous_requests_are_refused_except_the_signed_ingest(att, t):
    from rest_framework.test import APIClient

    for method, path in endpoints(t.device.public_id, att.establishment.public_id):
        assert getattr(APIClient(), method)(f"{BASE}{path}").status_code in (401, 403)


# ------------------------------------------------------------------------------------------ Isolation entre entreprises (BOLA)

def test_another_tenant_cannot_see_or_act_on_devices_events_anomalies_or_mappings(att, t, make_company, make_user, grant, api):
    t.post(body_of(ev(ts=iso(h=5), direction="in"), ev(user="99", ts=iso(h=6))))
    other = make_company()
    intruder = make_user()
    grant(intruder, other, [c for c, _ in ap.CATALOG])  # TOUTES les permissions du pointage, dans SON entreprise
    evil = api(intruder, other)
    device_id = t.device.public_id
    assert evil.get(f"{BASE}/devices/").data["count"] == 0
    for method, path in [("get", f"/devices/{device_id}/"), ("patch", f"/devices/{device_id}/"), ("post", f"/devices/{device_id}/rotate-secret/"),
                         ("post", f"/devices/{device_id}/activate/"), ("get", f"/devices/{device_id}/mappings/"),
                         ("post", f"/devices/{device_id}/mappings/"), ("post", f"/devices/{device_id}/sync/")]:
        r = getattr(evil, method)(f"{BASE}{path}", {"terminal_user_id": "1", "employee_ref": 1}, format="json")
        assert r.status_code == 404, (method, path, r.status_code)
    assert evil.get(f"{BASE}/events/").data["count"] == 0 and evil.get(f"{BASE}/presence/").data["count"] == 0
    assert evil.get(f"{BASE}/anomalies/").data["count"] == 0
    with att.T():
        anomaly = AttendanceAnomaly.objects.first()
        mapping_id = t.device.mappings.first().id
    assert evil.post(f"{BASE}/anomalies/{anomaly.public_id}/resolve/", {"status": "resolved", "note": "x"}, format="json").status_code == 404
    assert evil.delete(f"{BASE}/devices/{device_id}/mappings/{mapping_id}/").status_code == 404
    with att.T():
        assert Device.objects.get(pk=t.device.pk).status == "active" and t.device.mappings.count() >= 1  # rien n'a bougé


def test_a_device_cannot_be_registered_on_another_tenants_establishment(att, make_company, make_user, grant, api):
    other = make_company()
    user = make_user()
    grant(user, other, [ap.DEVICE_MANAGE, ap.DEVICE_READ])
    r = api(user, other).post(f"{BASE}/devices/", {"establishment": str(att.establishment.public_id), "name": "x", "vendor": "generic_json",
                                                   "serial_number": "ZZZ"}, format="json")
    assert r.status_code == 400 and r.data["code"] == "attendance.establishment_not_found"


# ------------------------------------------------------------------------------------------ 2FA sur le sensible

@override_settings(ENFORCE_2FA_FOR_SENSITIVE=True)
def test_sensitive_attendance_permissions_require_two_factor_when_enforced(att, t):
    admin = att.client_for(att.admin)
    for method, path in [("get", "/events/"), ("get", "/presence/"), ("post", f"/devices/{t.device.public_id}/rotate-secret/"),
                         ("put", f"/policies/{att.establishment.public_id}/"), ("get", "/consents/")]:
        r = getattr(admin, method)(f"{BASE}{path}", {}, format="json") if method != "get" else admin.get(f"{BASE}{path}")
        assert r.status_code == 403 and r.data["code"] == "auth.2fa_required", (method, path)
    assert admin.get(f"{BASE}/devices/").status_code == 200       # device.read n'est pas sensible
    assert admin.get(f"{BASE}/anomalies/").status_code == 200     # anomaly.read non plus
    assert t.post(body_of(ev(ts=iso(h=5)))).status_code == 200     # l'ingestion d'un terminal n'est pas concernée


# ------------------------------------------------------------------------------------------ Équipements via l'API

def test_device_lifecycle_and_connector_catalogue(att):
    client = att.client_for(att.admin)
    vendors = {c["vendor"]: c for c in client.get(f"{BASE}/connectors/").data}
    assert vendors["generic_json"]["supports_push"] and not vendors["generic_json"]["supports_pull"]
    assert vendors["generic_http_pull"]["config_keys"] == ["base_url"]
    created = client.post(f"{BASE}/devices/", {"establishment": str(att.establishment.public_id), "name": "Porte A", "vendor": "generic_json",
                                               "serial_number": "SN-LIFE"}, format="json").data
    url = f"{BASE}/devices/{created['id']}"
    assert client.post(f"{url}/activate/").data["status"] == "active"
    assert client.post(f"{url}/activate/").status_code == 400                        # déjà actif
    assert client.patch(f"{url}/", {"name": "Porte A (est)", "timezone": "Indian/Antananarivo"}, format="json").data["name"] == "Porte A (est)"
    assert client.patch(f"{url}/", {"serial_number": "AUTRE"}, format="json").status_code in (200, 400)  # champ non modifiable ignoré
    assert client.patch(f"{url}/", {"timezone": "Mars/Olympus"}, format="json").data["code"] == "attendance.invalid_timezone"
    assert client.post(f"{url}/disable/").data["status"] == "disabled"
    assert client.post(f"{url}/activate/").data["status"] == "active"                # réactivation permise
    assert client.post(f"{url}/disable/").data["status"] == "disabled"
    assert client.post(f"{url}/retire/").data["status"] == "retired"
    assert client.post(f"{url}/activate/").status_code == 400                        # un équipement retiré est définitif


def test_mappings_through_the_api(att, t):
    client = att.client_for(att.admin)
    url = f"{BASE}/devices/{t.device.public_id}/mappings/"
    assert [m["terminal_user_id"] for m in client.get(url).data] == ["42"]
    assert client.post(url, {"terminal_user_id": "42", "employee_ref": 5}, format="json").data["code"] == "attendance.mapping_exists"
    made = client.post(url, {"terminal_user_id": "43", "employee_ref": 1002}, format="json")
    assert made.status_code == 201 and client.delete(f"{url}{made.data['id']}/").status_code == 204
    assert client.delete(f"{url}{made.data['id']}/").status_code == 404
    assert client.post(url, {"terminal_user_id": "", "employee_ref": 0}, format="json").status_code == 400


# ------------------------------------------------------------------------------------------ Anomalies via l'API

def test_anomalies_can_be_filtered_and_resolved_once_with_a_note(att, t):
    t.post(body_of(ev(user="99", ts=iso(h=5)), ev(ts=iso(h=6), direction="in")))
    client = att.client_for(att.admin)
    rows = client.get(f"{BASE}/anomalies/?status=open").data["results"]
    assert {r["kind"] for r in rows} == {"unmapped_user", "missing_out"}
    only = client.get(f"{BASE}/anomalies/?kind=unmapped_user").data["results"]
    assert len(only) == 1 and only[0]["details"] == {"terminal_user_id": "99"}
    url = f"{BASE}/anomalies/{only[0]['id']}/resolve/"
    assert client.post(url, {"status": "ignored", "note": ""}, format="json").status_code == 400  # note obligatoire
    assert client.post(url, {"status": "ignored", "note": "Visiteur, sans salarié associé"}, format="json").data["status"] == "ignored"
    assert client.post(url, {"status": "resolved", "note": "encore"}, format="json").data["code"] == "attendance.already_resolved"
    t.post(body_of(ev(user="99", ts=iso(h=7))))  # nouvelle détection identique : l'anomalie traitée n'est PAS rouverte
    assert client.get(f"{BASE}/anomalies/?kind=unmapped_user").data["results"][0]["status"] == "ignored"


def test_event_listing_never_exposes_raw_payloads_or_secrets(att, t):
    t.post(body_of(ev(ts=iso(h=5), badge_serial="CONFIDENTIEL")))
    text = str(att.client_for(att.admin).get(f"{BASE}/events/").json()) + str(att.client_for(att.admin).get(f"{BASE}/devices/").json())
    assert "CONFIDENTIEL" not in text and "secret_enc" not in text and "pull_credential" not in text
