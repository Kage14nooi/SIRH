import re
from datetime import timedelta

import pytest
from django.core import mail
from django.test import override_settings
from django.utils import timezone
from rest_framework.test import APIClient

from apps.accounts import permissions as perms
from apps.accounts.models import AccessRole, Membership, User, UserToken

PW = "N0uveau-motdepasse-Solide"
MEMBERSHIPS = "/api/v1/memberships/"


def token_from_mail(index=-1):
    return re.search(r"token=([\w-]+)", mail.outbox[index].body).group(1)


@pytest.fixture
def admin_ctx(make_company, api):
    company = make_company()
    return company, api(company.owner, company)


def admin_role_id(company):
    return AccessRole.unscoped.get(company=company, name="Administrateur").id


def test_invite_sends_email_and_never_returns_token(admin_ctx):
    company, client = admin_ctx
    r = client.post(MEMBERSHIPS, {"email": "New@Example.test", "role_id": admin_role_id(company)}, format="json")
    assert r.status_code == 201 and r.data["status"] == "invited" and r.data["user_email"] == "new@example.test"
    assert "token" not in str(r.data) and len(mail.outbox) == 1
    assert mail.outbox[0].to == ["new@example.test"]
    assert UserToken.objects.get().token_hash != token_from_mail()  # seul le hash est stocké


def test_activation_sets_password_and_activates_membership(admin_ctx):
    company, client = admin_ctx
    client.post(MEMBERSHIPS, {"email": "n@example.test", "role_id": admin_role_id(company)}, format="json")
    raw = token_from_mail()
    anon = APIClient()
    assert anon.post("/api/v1/auth/activate/", {"token": raw, "password": PW}, format="json").status_code == 200
    user = User.objects.get(email="n@example.test")
    assert user.status == "active"
    assert Membership.unscoped.get(user=user).status == "active"
    assert anon.post("/api/v1/auth/login/", {"email": "n@example.test", "password": PW}, format="json").status_code == 200


def test_token_is_single_use_and_expires(admin_ctx):
    company, client = admin_ctx
    client.post(MEMBERSHIPS, {"email": "n@example.test", "role_id": admin_role_id(company)}, format="json")
    raw = token_from_mail()
    anon = APIClient()
    assert anon.post("/api/v1/auth/activate/", {"token": raw, "password": PW}, format="json").status_code == 200
    r = anon.post("/api/v1/auth/activate/", {"token": raw, "password": PW}, format="json")
    assert r.status_code == 400 and r.data["code"] == "token.invalid"
    client.post(MEMBERSHIPS, {"email": "m@example.test", "role_id": admin_role_id(company)}, format="json")
    UserToken.objects.filter(user__email="m@example.test").update(expires_at=timezone.now())
    assert anon.post(
        "/api/v1/auth/activate/", {"token": token_from_mail(), "password": PW}, format="json"
    ).status_code == 400


def test_existing_active_user_gets_immediate_access(admin_ctx, make_user):
    company, client = admin_ctx
    other = make_user(email="exists@example.test")
    r = client.post(MEMBERSHIPS, {"email": other.email, "role_id": admin_role_id(company)}, format="json")
    assert r.status_code == 201 and r.data["status"] == "active"
    assert "token=" not in mail.outbox[-1].body


def test_duplicate_invite_is_rejected(admin_ctx):
    company, client = admin_ctx
    body = {"email": "d@example.test", "role_id": admin_role_id(company)}
    assert client.post(MEMBERSHIPS, body, format="json").status_code == 201
    r = client.post(MEMBERSHIPS, body, format="json")
    assert r.status_code == 400 and r.data["code"] == "membership.exists"


def test_cannot_invite_with_other_tenants_role(admin_ctx, make_company):
    _, client = admin_ctx
    other = make_company()
    r = client.post(MEMBERSHIPS, {"email": "x@example.test", "role_id": admin_role_id(other)}, format="json")
    assert r.status_code == 400 and r.data["code"] == "role.not_found"


def test_invite_needs_manage_permission(make_company, make_user, grant, api):
    company, user = make_company(), make_user()
    grant(user, company, [perms.MEMBERSHIPS_READ])
    r = api(user, company).post(MEMBERSHIPS, {"email": "x@example.test", "role_id": 1}, format="json")
    assert r.status_code == 403


def test_no_privilege_escalation_through_invitation(make_company, make_user, grant, api):
    company, user = make_company(), make_user()
    grant(user, company, [perms.MEMBERSHIPS_MANAGE, perms.MEMBERSHIPS_READ, perms.ROLES_READ])
    r = api(user, company).post(
        MEMBERSHIPS, {"email": "x@example.test", "role_id": admin_role_id(company)}, format="json"
    )
    assert r.status_code == 403 and r.data["code"] == "access.escalation"


# --- réinitialisation ------------------------------------------------------------------------

def test_reset_request_is_identical_for_unknown_email(make_user):
    make_user(email="known@example.test")
    c = APIClient()
    a = c.post("/api/v1/auth/password-reset/", {"email": "known@example.test"}, format="json")
    b = c.post("/api/v1/auth/password-reset/", {"email": "nobody@example.test"}, format="json")
    assert a.status_code == b.status_code == 202 and a.data == b.data
    assert len(mail.outbox) == 1


def test_reset_changes_password_unlocks_and_kills_sessions(make_user, api):
    user = make_user(email="r@example.test", password="Ancien-mdp-123456")
    user.failed_login_count, user.locked_until = 5, timezone.now() + timedelta(minutes=10)
    user.save()
    session_client = api(user)
    assert session_client.get("/api/v1/me/").status_code == 200
    APIClient().post("/api/v1/auth/password-reset/", {"email": "r@example.test"}, format="json")
    anon = APIClient()
    r = anon.post("/api/v1/auth/password-reset/confirm/", {"token": token_from_mail(), "password": PW}, format="json")
    assert r.status_code == 200
    r = anon.post("/api/v1/auth/login/", {"email": "r@example.test", "password": PW}, format="json")
    assert r.status_code == 200
    assert session_client.get("/api/v1/me/").status_code in (401, 403)  # ancienne session invalidée


@override_settings(AUTH_PASSWORD_VALIDATORS=[
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 12}}
])
def test_password_policy_is_enforced_on_reset(make_user):
    make_user(email="p@example.test")
    APIClient().post("/api/v1/auth/password-reset/", {"email": "p@example.test"}, format="json")
    r = APIClient().post(
        "/api/v1/auth/password-reset/confirm/", {"token": token_from_mail(), "password": "court"}, format="json"
    )
    assert r.status_code == 400 and "password" in r.data["details"]


def test_reset_token_cannot_activate_account(make_user):
    make_user(email="k@example.test")
    APIClient().post("/api/v1/auth/password-reset/", {"email": "k@example.test"}, format="json")
    r = APIClient().post("/api/v1/auth/activate/", {"token": token_from_mail(), "password": PW}, format="json")
    assert r.status_code == 400
