"""Tests de sécurité transverses (OWASP ASVS / Top 10). Chaque test nomme la protection vérifiée."""
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import pytest
from django.apps import apps as django_apps
from django.conf import settings
from django.core.cache import cache
from django.test import override_settings
from rest_framework.test import APIClient
from rest_framework.throttling import SimpleRateThrottle

from apps.core import net
from apps.core.tenant_context import tenant_context
from apps.tenants.models import Establishment

BACKEND_DIR = Path(__file__).resolve().parents[3]
APPS_DIR = BACKEND_DIR / "apps"
LOGIN = "/api/v1/auth/login/"
STRONG = {
    "DJANGO_SECRET_KEY": "k7Hq2vNz9XwPdL4sRtYb8UcAeJmFgT3oVnQxZ6yWiBhD1lSaCuKpEr5MjGfOtIvX",
    "FIELD_ENCRYPTION_KEY": "Zm9yLXRlc3Rpbmctb25seS0zMi1ieXRlcy1rZXkhISE=",
    "MYSQL_PASSWORD": "a-long-random-db-password-9f3k2",
    "DJANGO_ALLOWED_HOSTS": "app.example.test",
}


# --- A01/A07 : IP réelle et throttle non contournable ------------------------------------------

class TestClientIp:
    def test_ignores_client_supplied_forwarded_entries(self):
        meta = {"REMOTE_ADDR": "172.19.0.8", "HTTP_X_FORWARDED_FOR": "1.2.3.4, 203.0.113.7"}
        assert net.client_ip(meta, hops=1) == "203.0.113.7"  # seule l'entrée de NOTRE proxy compte

    def test_no_proxy_means_remote_addr_only(self):
        meta = {"REMOTE_ADDR": "198.51.100.2", "HTTP_X_FORWARDED_FOR": "6.6.6.6"}
        assert net.client_ip(meta, hops=0) == "198.51.100.2"

    @pytest.mark.parametrize("bad", ["not-an-ip", "<script>", "1.2.3.4; DROP TABLE", ""])
    def test_garbage_falls_back_to_remote(self, bad):
        meta = {"REMOTE_ADDR": "198.51.100.2", "HTTP_X_FORWARDED_FOR": bad}
        assert net.client_ip(meta, hops=1) == "198.51.100.2"


def test_login_throttle_cannot_be_bypassed_by_forging_xff(db, monkeypatch):
    """Avant correction : DRF utilisait TOUT l'en-tête comme identité, donc changer la partie
    gauche de X-Forwarded-For donnait un compteur neuf à chaque requête."""
    cache.clear()
    monkeypatch.setitem(SimpleRateThrottle.THROTTLE_RATES, "login", "3/min")
    client = APIClient()
    body = {"email": "x@example.test", "password": "pas-le-bon"}
    statuses = [
        client.post(LOGIN, body, format="json", HTTP_X_FORWARDED_FOR=f"10.9.8.{i}, 203.0.113.9").status_code
        for i in range(5)
    ]
    assert statuses[:3] == [401, 401, 401] and statuses[3:] == [429, 429]
    # Un AUTRE client réel (dernière entrée différente) n'est pas pénalisé.
    other = client.post(LOGIN, body, format="json", HTTP_X_FORWARDED_FOR="10.9.8.1, 203.0.113.10")
    assert other.status_code == 401
    cache.clear()


# --- A05 : en-têtes, CORS, documentation ---------------------------------------------------------

def test_security_headers_on_api_responses(client):
    r = client.get("/health/")
    assert r["X-Frame-Options"] == "DENY"
    assert r["X-Content-Type-Options"] == "nosniff"
    assert r["Referrer-Policy"] == "same-origin"
    assert "X-Request-Id" in r


def test_no_cors_headers_even_for_cross_origin_preflight(client):
    r = client.options("/api/v1/me/", HTTP_ORIGIN="https://evil.test", HTTP_ACCESS_CONTROL_REQUEST_METHOD="GET")
    assert "Access-Control-Allow-Origin" not in r
    r = client.get("/api/v1/me/", HTTP_ORIGIN="https://evil.test")
    assert "Access-Control-Allow-Origin" not in r and "Access-Control-Allow-Credentials" not in r


def test_session_cookie_flags(make_user):
    client = APIClient()
    make_user(email="c@example.test", password="S3cret-pass-xyz")
    r = client.post(LOGIN, {"email": "c@example.test", "password": "S3cret-pass-xyz"}, format="json")
    cookie = r.cookies["sessionid"]
    assert cookie["httponly"] and cookie["samesite"] == "Lax"
    assert settings.SESSION_COOKIE_SECURE is False  # test : HTTP ; la production l'impose (voir test prod)


@override_settings(ENABLE_API_DOCS=False)
def test_api_docs_and_schema_are_off_by_default_in_production(make_user, api):
    client = api(make_user())
    assert client.get("/api/v1/schema/").status_code == 404
    assert client.get("/api/v1/docs/").status_code == 404


# --- A02/A05 : configuration de production -------------------------------------------------------

def _run_prod(extra_env=None, args=("check", "--deploy", "--fail-level", "WARNING")):
    env = {k: v for k, v in os.environ.items() if k not in STRONG}
    env.update(STRONG)
    env.update({"DJANGO_SETTINGS_MODULE": "config.settings.prod"})
    env.update(extra_env or {})
    return subprocess.run([sys.executable, "manage.py", *args], cwd=BACKEND_DIR, env=env, capture_output=True, text=True)


def test_prod_settings_pass_django_deploy_checks():
    r = _run_prod()
    assert r.returncode == 0, r.stdout[-1500:] + r.stderr[-1500:]


@pytest.mark.parametrize(
    "override",
    [
        {"DJANGO_SECRET_KEY": "change-me-long-random-string"},
        {"DJANGO_SECRET_KEY": "short"},
        {"FIELD_ENCRYPTION_KEY": "change-me-generate-a-fernet-key"},
        {"MYSQL_PASSWORD": "change-me"},
        {"DJANGO_ALLOWED_HOSTS": "*"},
        {"DJANGO_ALLOWED_HOSTS": ""},
    ],
)
def test_prod_refuses_to_start_with_example_or_weak_secrets(override):
    r = _run_prod(override, args=("check",))
    assert r.returncode != 0 and "ImproperlyConfigured" in r.stderr


# --- A07 : session ---------------------------------------------------------------------------------

def test_session_has_an_absolute_lifetime(make_user, api):
    user = make_user()
    client = api(user)
    assert client.get("/api/v1/me/").status_code == 200  # pose login_at
    session = client.session
    session["login_at"] = time.time() - settings.SESSION_ABSOLUTE_SECONDS - 5
    session.save()
    assert client.get("/api/v1/me/").status_code in (401, 403)


# --- A01 : CSRF sur les écritures authentifiées -------------------------------------------------

def test_authenticated_writes_require_csrf_token(make_company, api):
    company = make_company()
    client = APIClient(enforce_csrf_checks=True)
    client.force_login(company.owner)
    client.credentials(HTTP_X_COMPANY_ID=str(company.public_id))
    forged = client.post("/api/v1/establishments/", {"code": "EVIL", "name": "x"}, format="json")
    assert forged.status_code == 403
    with tenant_context(company.id):
        assert not Establishment.objects.filter(code="EVIL").exists()
    token = client.get("/api/v1/auth/csrf/").data["csrf_token"]
    ok = client.post("/api/v1/establishments/", {"code": "OK1", "name": "x"}, format="json", HTTP_X_CSRFTOKEN=token)
    assert ok.status_code == 201


# --- A03 : injection -----------------------------------------------------------------------------

SQLI = ["x' OR '1'='1", "%' OR company_id > 0 --", "1; DROP TABLE establishment;--", "\" OR \"\"=\""]


@pytest.mark.parametrize("payload", SQLI)
def test_sql_injection_payloads_in_filters_are_inert(make_company, make_user, grant, api, payload):
    from apps.tenants import permissions as p

    a, b, user = make_company(), make_company(), make_user()
    with tenant_context(b.id):
        Establishment.objects.create(code="SECRETB", name="Confidentiel B")
    with tenant_context(a.id):
        Establishment.objects.create(code="A1", name="Site A")
    grant(user, a, [p.ESTABLISHMENT_READ])
    client = api(user, a)
    for query in ({"search": payload}, {"status": payload}, {"ordering": payload}, {"page": payload}):
        r = client.get("/api/v1/establishments/", query)
        assert r.status_code in (200, 404, 400)
        if r.status_code == 200:
            assert all(row["code"] != "SECRETB" for row in r.data["results"])
    with tenant_context(a.id):
        assert Establishment.objects.count() == 1  # la table existe toujours, rien n'a fui


def test_mass_assignment_cannot_target_another_tenant_or_set_protected_fields(make_company, make_user, grant, api):
    from apps.tenants import permissions as p

    a, b, user = make_company(), make_company(), make_user()
    grant(user, a, [p.ESTABLISHMENT_CREATE, p.ESTABLISHMENT_READ])
    r = api(user, a).post(
        "/api/v1/establishments/",
        {"code": "MA", "name": "x", "company": b.id, "company_id": b.id, "id": 1, "status": "closed", "public_id": "x"},
        format="json",
    )
    assert r.status_code == 201 and r.data["status"] == "active"
    created = Establishment.unscoped.get(code="MA")
    assert created.company_id == a.id


# --- Garde-fous d'architecture (ASVS V1, V6, V8) -----------------------------------------------------

def _source_files():
    return [p for p in APPS_DIR.rglob("*.py") if "tests" not in p.parts and "migrations" not in p.parts]


def test_no_raw_sql_dynamic_code_or_unsafe_html_in_application_code():
    forbidden = re.compile(r"\.raw\(|\.extra\(|RawSQL|connection\.cursor|\beval\(|\bexec\(|pickle\.loads|mark_safe|shell=True|yaml\.load\(")
    hits = [f"{p.relative_to(BACKEND_DIR)}:{i}" for p in _source_files()
            for i, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1) if forbidden.search(line)]
    assert hits == [], f"Constructions dangereuses : {hits}"


def test_money_never_uses_float():
    """Règle CLAUDE.md : argent en Decimal. Interdit tout FloatField / float( dans le code applicatif."""
    hits = [str(p.relative_to(BACKEND_DIR)) for p in _source_files() if re.search(r"FloatField|\bfloat\(", p.read_text(encoding="utf-8"))]
    assert hits == [], f"float utilisé dans : {hits}"


BIOMETRIC = re.compile(r"template|fingerprint|minutia|iris|faceprint|face_?vector|biometric|embedding", re.I)

# Champs de GOUVERNANCE biométrique (indicateurs et références de documents), jamais de donnée biométrique. Chacun est
# limité à un type incapable de porter un gabarit ou une image : booléen, JSON de libellés, chaîne <= 255 caractères.
GOVERNANCE_FIELDS = {
    "attendance.AttendancePolicy.biometric_allowed": "BooleanField",
    "attendance.AttendancePolicy.biometric_methods": "JSONField",
    "attendance.AttendancePolicy.biometric_legal_basis_ref": "CharField",
    "attendance.AttendancePolicy.biometric_assessment_ref": "CharField",
    "attendance.AttendancePolicy.biometric_consent_required": "BooleanField",
}


def test_no_model_can_store_raw_biometric_data():
    """Règle CLAUDE.md / ADR D6 : jamais de gabarit biométrique, uniquement des événements de pointage.
    Un champ dont le nom évoque la biométrie n'est admis que s'il figure dans la liste blanche de gouvernance ET si son
    type ne peut pas contenir de donnée (booléen, JSON, chaîne courte)."""
    offenders = []
    for m in django_apps.get_models():
        if m._meta.app_label in {"auth", "contenttypes", "sessions"}:
            continue
        for f in m._meta.get_fields():
            label = f"{m._meta.label}.{f.name}"
            if not BIOMETRIC.search(f.name):
                continue
            expected = GOVERNANCE_FIELDS.get(label)
            too_long = expected == "CharField" and getattr(f, "max_length", 0) > 255
            if expected != type(f).__name__ or too_long:
                offenders.append(label)
    assert offenders == [], f"Champ biométrique interdit ou mal typé : {offenders}"


def test_governance_allowlist_has_no_stale_entries():
    existing = {f"{m._meta.label}.{f.name}" for m in django_apps.get_models() for f in m._meta.get_fields()}
    assert set(GOVERNANCE_FIELDS) <= existing


def test_container_does_not_run_as_root():
    dockerfile = (BACKEND_DIR / "Dockerfile").read_text(encoding="utf-8")
    users = re.findall(r"^USER\s+(\S+)", dockerfile, re.M)
    assert users and users[-1] not in {"root", "0"}


def test_dependencies_are_pinned_for_reproducible_builds():
    constraints = (BACKEND_DIR / "requirements" / "constraints.txt").read_text(encoding="utf-8").splitlines()
    assert constraints and all("==" in line for line in constraints if line.strip())
    assert any(line.lower().startswith("django==") for line in constraints)


# --- A09 : journalisation -----------------------------------------------------------------------------

def test_permanent_audit_pipeline_failure_is_logged_as_error(db, monkeypatch, caplog):
    from apps.core import events, relay

    events.publish("x.y", aggregate_type="x", aggregate_id=1, company_id=None)
    monkeypatch.setattr(relay, "_handlers", [lambda e: (_ for _ in ()).throw(RuntimeError("boom"))])
    with caplog.at_level("ERROR"):
        for _ in range(relay.MAX_ATTEMPTS):
            relay.relay_pending()
    assert "outbox_event_permanently_failed" in caplog.text
