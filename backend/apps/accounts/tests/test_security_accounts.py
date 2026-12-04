"""Authentification et contrôle d'accès : tests de sécurité (ASVS V2, V3, V4)."""
import hashlib
import re

import pytest
from django.conf import settings
from django.core import mail
from rest_framework.test import APIClient

from apps.accounts import permissions as perms
from apps.audit.permissions import AUDIT_READ
from apps.accounts import services, two_factor
from apps.accounts.models import AccessRole, Membership, User
from apps.core import relay
from apps.core.tenant_context import tenant_context
from apps.audit.models import AuditLog

LOGIN = "/api/v1/auth/login/"
PW = "S3cret-pass-xyz"


def attempt(client, email, password="mauvais"):
    return client.post(LOGIN, {"email": email, "password": password}, format="json")


# --- A07 : énumération de comptes -----------------------------------------------------------------

def test_lockout_is_indistinguishable_between_known_and_unknown_accounts(make_user):
    """Avant correction : un compte réel passait à 403 « verrouillé » après 5 échecs alors qu'un email
    inconnu restait 401 : l'attaquant en déduisait quels comptes existent."""
    make_user(email="reel@example.test")
    client = APIClient()
    traces = {}
    for email in ("reel@example.test", "fantome@example.test"):
        traces[email] = [attempt(client, email).status_code for _ in range(settings.LOGIN_MAX_FAILURES + 2)]
    assert traces["reel@example.test"] == traces["fantome@example.test"]
    assert traces["reel@example.test"][-1] == 403


def test_unknown_and_wrong_password_return_identical_bodies(make_user):
    make_user(email="reel@example.test")
    a, b = attempt(APIClient(), "reel@example.test"), attempt(APIClient(), "fantome@example.test")
    assert (a.status_code, a.data["code"], a.data["message"]) == (b.status_code, b.data["code"], b.data["message"])


def test_login_rejects_oversized_password_before_hashing(make_user):
    r = attempt(APIClient(), "a@example.test", "x" * 129)
    assert r.status_code == 400


# --- A07 : concurrence (courses critiques) ----------------------------------------------------------------

def test_failed_login_counter_is_atomic_under_concurrency(make_user):
    """Deux requêtes parallèles lisent chacune l'état initial. Avec « lire +1 écrire », un échec est perdu."""
    user = make_user()
    first, second = User.objects.get(pk=user.pk), User.objects.get(pk=user.pk)  # deux lectures « simultanées »
    services.register_failure(first)
    services.register_failure(second)
    assert User.objects.get(pk=user.pk).failed_login_count == 2


def test_totp_step_can_be_claimed_only_once(make_user):
    """Deux requêtes avec le MÊME code TOTP : une seule doit être acceptée (anti-rejeu concurrent)."""
    user = make_user()
    a, b = User.objects.get(pk=user.pk), User.objects.get(pk=user.pk)
    assert two_factor.claim_totp_step(a, 12345) is True
    assert two_factor.claim_totp_step(b, 12345) is False
    assert two_factor.claim_totp_step(b, 12344) is False  # un pas plus ancien est refusé aussi


def test_recovery_codes_are_strong_and_not_stored_as_plain_sha256(make_user):
    user = make_user()
    secret, _ = two_factor.begin_setup(user)
    from apps.accounts import totp
    codes = two_factor.confirm_setup(user, totp.code_at(secret, totp.current_step()))
    assert all(re.fullmatch(r"[0-9a-f]{10}-[0-9a-f]{10}", c) for c in codes)  # 80 bits
    stored = set(user.recovery_codes.values_list("code_hash", flat=True))
    for c in codes:
        assert hashlib.sha256(c.encode()).hexdigest() not in stored  # un dump seul ne permet pas de tester des codes


# --- A01 : IP réelle dans l'audit ---------------------------------------------------------------------------

def test_audit_records_real_client_ip_not_the_proxy_and_not_a_forged_value(make_user):
    make_user(email="ip@example.test", password=PW)
    APIClient().post(
        LOGIN, {"email": "ip@example.test", "password": PW}, format="json",
        REMOTE_ADDR="172.19.0.8", HTTP_X_FORWARDED_FOR="6.6.6.6, 203.0.113.7",
    )
    relay.relay_pending()
    assert AuditLog.objects.get(action="auth.login_succeeded").ip_address == "203.0.113.7"


# --- A07 : jetons --------------------------------------------------------------------------------------------

def test_email_links_carry_the_token_in_the_url_fragment(make_company, api):
    """Un fragment (#) n'est jamais envoyé au serveur : pas de jeton dans les journaux Nginx ni le Referer."""
    company = make_company()
    role = AccessRole.unscoped.get(company=company, name="Employé").id
    api(company.owner, company).post("/api/v1/memberships/", {"email": "n@example.test", "role_id": role}, format="json")
    link = re.search(r"https?://\S+", mail.outbox[-1].body).group(0)
    assert "#token=" in link and "?token=" not in link


# --- A01 : contrôle d'accès au niveau fonction (BFLA) -----------------------------------------------------------

@pytest.fixture
def low_manager(make_company, make_user, grant, api):
    company, user = make_company(), make_user()
    grant(user, company, [perms.MEMBERSHIPS_MANAGE, perms.MEMBERSHIPS_READ, perms.ROLES_READ, perms.ROLES_MANAGE])
    return company, api(user, company)


def test_low_privilege_manager_cannot_suspend_or_demote_an_administrator(low_manager):
    company, client = low_manager
    admin_membership = Membership.unscoped.get(company=company, user=company.owner)
    url = f"/api/v1/memberships/{admin_membership.id}/"
    r = client.patch(url, {"status": "suspended"}, format="json")
    assert r.status_code == 403 and r.data["code"] == "access.hierarchy"
    employee = AccessRole.unscoped.get(company=company, name="Employé").id
    assert client.patch(url, {"role_id": employee}, format="json").status_code == 403
    admin_membership.refresh_from_db()
    assert admin_membership.status == "active"


def test_low_privilege_manager_cannot_alter_or_delete_a_more_powerful_role(low_manager, make_company):
    company, client = low_manager
    with tenant_context(company.id):
        from apps.accounts.models import Permission, RolePermission
        role = AccessRole.objects.create(company=company, name="Auditeur")
        RolePermission.objects.create(role=role, permission=Permission.objects.get(code=AUDIT_READ))
    assert client.patch(f"/api/v1/roles/{role.id}/", {"permissions": []}, format="json").data["code"] == "access.hierarchy"
    assert client.delete(f"/api/v1/roles/{role.id}/").status_code == 403


def test_scoped_membership_does_not_grant_company_wide_permissions(make_company, make_user, api):
    """Un rôle donné « à soi-même » (self) ne doit pas agir sur toute l'entreprise. Avant correction,
    le périmètre était stocké mais ignoré : toute permission valait pour l'entreprise entière."""
    company, user = make_company(), make_user()
    services.sync_permission_catalog()
    with tenant_context(company.id):
        from apps.accounts.models import Permission, RolePermission
        role = AccessRole.objects.create(company=company, name="Lecteur perso")
        RolePermission.objects.create(role=role, permission=Permission.objects.get(code="tenants.establishment.read"))
        Membership.objects.create(company=company, user=user, role=role, scope_type="self", status="active")
    client = api(user, company)
    assert client.get("/api/v1/establishments/").status_code == 403
    assert client.get("/api/v1/me/").data["permissions"] == []
