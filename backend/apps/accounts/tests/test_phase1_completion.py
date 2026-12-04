"""Fin de phase 1 : 2FA obligatoire pour les permissions sensibles, sessions actives, changement de mot de passe,
cache de permissions par requête, registre de permissions."""
import hashlib

import pytest
from django.core import mail
from django.db import connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from rest_framework.test import APIClient

from apps.accounts import permissions as perms
from apps.accounts import selectors, totp, two_factor
from apps.accounts.models import User, UserSession
from apps.audit.permissions import AUDIT_READ
from apps.core import crypto, permission_registry
from apps.core.request_context import permission_cache

PW = "S3cret-pass-xyz"
NEW_PW = "Nouveau-mdp-Solide-2026"
LOGIN = "/api/v1/auth/login/"


def login_client(email, password=PW):
    client = APIClient()
    assert client.post(LOGIN, {"email": email, "password": password}, format="json").status_code == 200
    return client


# ------------------------------------------------------------------ Registre de permissions

def test_registry_aggregates_every_app_and_marks_sensitive_codes():
    codes = set(permission_registry.all_codes())
    assert {perms.ROLES_MANAGE, AUDIT_READ, "tenants.company.read", "payroll.run.approve"} <= codes
    sensitive = permission_registry.sensitive_codes()
    assert {perms.ROLES_MANAGE, perms.MEMBERSHIPS_MANAGE, AUDIT_READ, "payroll.run.pay"} <= sensitive
    assert "tenants.company.read" not in sensitive and "payroll.ruleset.read" not in sensitive


def test_registry_refuses_duplicates_unknown_sensitive_and_foreign_prefixes():
    with pytest.raises(ValueError, match="déjà déclarée"):
        permission_registry.register("evil", [("accounts.role.read", "doublon")])
    with pytest.raises(ValueError, match="inconnues"):
        permission_registry.register("zz", [("zz.a.b", "x")], sensitive=["zz.nope.nope"])
    with pytest.raises(ValueError, match="doit commencer par"):
        permission_registry.register("zz", [("autre.a.b", "x")])
    assert "zz" not in permission_registry._entries


def test_system_administrator_role_receives_every_registered_permission(make_company):
    from apps.accounts.models import AccessRole, RolePermission

    company = make_company()
    role = AccessRole.unscoped.get(company=company, name="Administrateur")
    held = set(RolePermission.unscoped.filter(role=role).values_list("permission__code", flat=True))
    assert held == set(permission_registry.all_codes())


# ------------------------------------------------------------------ 2FA obligatoire pour le sensible

@override_settings(ENFORCE_2FA_FOR_SENSITIVE=True)
def test_sensitive_permission_requires_two_factor_when_enforced(make_company, api):
    company = make_company()
    client = api(company.owner, company)
    assert client.get("/api/v1/roles/").status_code == 200  # roles.read n'est pas sensible
    refused = client.post("/api/v1/roles/", {"name": "R", "permissions": []}, format="json")
    assert refused.status_code == 403 and refused.data["code"] == "auth.2fa_required"
    assert client.get("/api/v1/audit/").data["code"] == "auth.2fa_required"
    assert client.get("/api/v1/me/").data["two_factor_required"] is True  # l'interface est invitée à l'activer

    secret, _ = two_factor.begin_setup(company.owner)
    two_factor.confirm_setup(company.owner, totp.code_at(secret, totp.current_step()))
    assert client.post("/api/v1/roles/", {"name": "R", "permissions": []}, format="json").status_code == 201
    assert client.get("/api/v1/me/").data["two_factor_required"] is False


@override_settings(ENFORCE_2FA_FOR_SENSITIVE=True)
def test_missing_permission_is_reported_as_forbidden_not_as_a_two_factor_hint(make_company, make_user, grant, api):
    company, user = make_company(), make_user()
    grant(user, company, [perms.ROLES_READ])
    r = api(user, company).post("/api/v1/roles/", {"name": "R", "permissions": []}, format="json")
    assert r.status_code == 403 and r.data["code"] != "auth.2fa_required"  # aucune fuite sur ce qui serait permis


def test_two_factor_policy_is_off_by_default_in_development(make_company, api):
    company = make_company()
    assert api(company.owner, company).post("/api/v1/roles/", {"name": "R", "permissions": []}, format="json").status_code == 201


# ------------------------------------------------------------------ Sessions actives

def test_sessions_are_listed_marked_current_and_revocable(make_user):
    user = make_user(email="s@example.test")
    a, b = login_client(user.email), login_client(user.email)
    sessions = a.get("/api/v1/auth/sessions/").data
    assert len(sessions) == 2 and sum(s["current"] for s in sessions) == 1
    other = next(s for s in sessions if not s["current"])
    assert a.delete(f"/api/v1/auth/sessions/{other['id']}/").status_code == 204
    assert b.get("/api/v1/me/").status_code in (401, 403)          # la session révoquée est morte immédiatement
    assert a.get("/api/v1/me/").status_code == 200
    assert len(a.get("/api/v1/auth/sessions/").data) == 1


def test_revoke_others_keeps_only_the_current_session(make_user):
    user = make_user(email="o@example.test")
    clients = [login_client(user.email) for _ in range(3)]
    assert clients[0].post("/api/v1/auth/sessions/revoke-others/").data["revoked_sessions"] == 2
    assert clients[0].get("/api/v1/me/").status_code == 200
    assert all(c.get("/api/v1/me/").status_code in (401, 403) for c in clients[1:])


def test_a_user_cannot_see_or_revoke_someone_elses_session(make_user):
    victim, attacker = make_user(email="v@example.test"), make_user(email="x@example.test")
    v, x = login_client(victim.email), login_client(attacker.email)
    victim_session = v.get("/api/v1/auth/sessions/").data[0]["id"]
    assert all(s["id"] != victim_session for s in x.get("/api/v1/auth/sessions/").data)
    assert x.delete(f"/api/v1/auth/sessions/{victim_session}/").status_code == 404
    assert v.get("/api/v1/me/").status_code == 200


def test_session_key_is_stored_encrypted_never_in_clear(make_user):
    user = make_user(email="k@example.test")
    client = login_client(user.email)
    key = client.cookies["sessionid"].value
    row = UserSession.objects.get(user=user)
    assert key.encode() not in bytes(row.session_key_enc) and crypto.decrypt(row.session_key_enc) == key
    assert row.session_hash == hashlib.sha256(key.encode()).hexdigest()


def test_logout_and_expiry_remove_sessions_from_the_list(make_user):
    from importlib import import_module

    from django.conf import settings

    user = make_user(email="l@example.test")
    a, b = login_client(user.email), login_client(user.email)
    a.post("/api/v1/auth/logout/")
    assert len(b.get("/api/v1/auth/sessions/").data) == 1
    import_module(settings.SESSION_ENGINE).SessionStore(b.cookies["sessionid"].value).delete()  # expiration côté serveur
    c = login_client(user.email)
    assert len(c.get("/api/v1/auth/sessions/").data) == 1             # la morte est purgée au passage


def test_sessions_require_authentication():
    assert APIClient().get("/api/v1/auth/sessions/").status_code in (401, 403)
    assert APIClient().post("/api/v1/auth/password/change/", {}, format="json").status_code in (401, 403)


# ------------------------------------------------------------------ Changement de mot de passe

def test_password_change_keeps_current_session_and_revokes_the_others(make_user):
    user = make_user(email="p@example.test")
    a, b = login_client(user.email), login_client(user.email)
    r = a.post("/api/v1/auth/password/change/", {"current_password": PW, "new_password": NEW_PW}, format="json")
    assert r.status_code == 200 and r.data["revoked_sessions"] == 1
    assert a.get("/api/v1/me/").status_code == 200                    # la session courante survit
    assert b.get("/api/v1/me/").status_code in (401, 403)             # les autres sont révoquées
    assert APIClient().post(LOGIN, {"email": user.email, "password": PW}, format="json").status_code == 401
    assert APIClient().post(LOGIN, {"email": user.email, "password": NEW_PW}, format="json").status_code == 200
    assert any("modifié" in m.subject for m in mail.outbox)           # l'utilisateur est prévenu


def test_password_change_requires_the_current_password_and_failures_count_toward_lockout(make_user):
    from django.conf import settings

    user = make_user(email="w@example.test")
    client = login_client(user.email)
    for _ in range(settings.LOGIN_MAX_FAILURES):
        r = client.post("/api/v1/auth/password/change/", {"current_password": "faux", "new_password": NEW_PW}, format="json")
    assert r.status_code == 400 and r.data["code"] == "auth.current_password_invalid"
    r = client.post("/api/v1/auth/password/change/", {"current_password": PW, "new_password": NEW_PW}, format="json")
    assert r.status_code == 403 and r.data["code"] == "auth.account_locked"   # une session volée ne peut pas deviner
    assert User.objects.get(pk=user.pk).check_password(PW)                    # rien n'a changé


def test_password_change_rejects_same_password_and_weak_policy(make_user):
    user = make_user(email="q@example.test")
    client = login_client(user.email)
    same = client.post("/api/v1/auth/password/change/", {"current_password": PW, "new_password": PW}, format="json")
    assert same.data["code"] == "auth.password_unchanged"
    with override_settings(AUTH_PASSWORD_VALIDATORS=[
        {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 12}}
    ]):
        weak = client.post("/api/v1/auth/password/change/", {"current_password": PW, "new_password": "court"}, format="json")
    assert weak.status_code == 400 and "password" in weak.data["details"]


def test_password_reset_clears_the_session_list(make_user):
    import re

    from apps.accounts.tokens import request_password_reset

    user = make_user(email="r@example.test")
    a = login_client(user.email)
    request_password_reset(user.email)
    raw = re.search(r"#token=([\w-]+)", mail.outbox[-1].body).group(1)
    assert APIClient().post("/api/v1/auth/password-reset/confirm/", {"token": raw, "password": NEW_PW}, format="json").status_code == 200
    assert UserSession.objects.filter(user=user).count() == 0
    assert a.get("/api/v1/me/").status_code in (401, 403)


# ------------------------------------------------------------------ Cache de permissions par requête

def test_permissions_are_computed_once_per_request_and_cleared_on_change(make_company):
    company = make_company()
    token = permission_cache.set({})                                   # ce que fait RequestContextMiddleware
    try:
        with CaptureQueriesContext(connection) as first:
            selectors.effective_permission_codes(company.owner, company.id)
        with CaptureQueriesContext(connection) as again:
            selectors.effective_permission_codes(company.owner, company.id)
        assert len(first) >= 1 and len(again) == 0
        selectors.clear_permission_cache()
        with CaptureQueriesContext(connection) as after_clear:
            selectors.effective_permission_codes(company.owner, company.id)
        assert len(after_clear) >= 1
    finally:
        permission_cache.reset(token)


def test_no_cache_outside_a_request(make_company):
    company = make_company()
    with CaptureQueriesContext(connection) as ctx:
        selectors.effective_permission_codes(company.owner, company.id)
        selectors.effective_permission_codes(company.owner, company.id)
    assert len(ctx) >= 2                                               # tâches Celery et scripts : toujours à jour


def test_permission_cache_does_not_leak_between_requests(make_company, make_user, grant, api):
    from apps.accounts.models import Membership

    company, user = make_company(), make_user()
    membership = grant(user, company, [perms.ROLES_READ])
    client = api(user, company)
    assert client.get("/api/v1/roles/").status_code == 200
    Membership.unscoped.filter(pk=membership.pk).update(status="revoked")
    assert client.get("/api/v1/roles/").status_code == 403             # nouvelle requête = nouveau calcul
