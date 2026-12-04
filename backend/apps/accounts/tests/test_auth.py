import pytest
from django.conf import settings
from rest_framework.test import APIClient

LOGIN = "/api/v1/auth/login/"


def login(client, email, password):
    return client.post(LOGIN, {"email": email, "password": password}, format="json")


def test_login_success_sets_session(make_user):
    user = make_user(email="ok@example.test", password="S3cret-pass-xyz")
    client = APIClient()
    assert login(client, "OK@example.test", "S3cret-pass-xyz").status_code == 200  # insensible à la casse
    assert client.get("/api/v1/me/").status_code == 200


def test_wrong_password_and_unknown_email_look_identical(make_user):
    make_user(email="known@example.test")
    r1 = login(APIClient(), "known@example.test", "mauvais")
    r2 = login(APIClient(), "inconnu@example.test", "mauvais")
    assert r1.status_code == r2.status_code == 401
    assert r1.data["code"] == r2.data["code"] == "auth.invalid_credentials"
    assert r1.data["message"] == r2.data["message"]


def test_account_locks_after_repeated_failures(make_user):
    make_user(email="lock@example.test")
    client = APIClient()
    for _ in range(settings.LOGIN_MAX_FAILURES):
        assert login(client, "lock@example.test", "mauvais").status_code == 401
    # Même le bon mot de passe est refusé pendant le verrouillage.
    r = login(client, "lock@example.test", "S3cret-pass-xyz")
    assert r.status_code == 403 and r.data["code"] == "auth.account_locked"


def test_success_resets_failure_counter(make_user):
    user = make_user(email="reset@example.test")
    client = APIClient()
    login(client, "reset@example.test", "mauvais")
    assert login(client, "reset@example.test", "S3cret-pass-xyz").status_code == 200
    user.refresh_from_db()
    assert user.failed_login_count == 0


@pytest.mark.parametrize("status", ["disabled", "locked", "invited"])
def test_inactive_accounts_cannot_login(make_user, status):
    make_user(email="x@example.test", status=status)
    assert login(APIClient(), "x@example.test", "S3cret-pass-xyz").status_code == 401


def test_disabled_user_session_is_invalidated(make_user, api):
    user = make_user()
    client = api(user)
    assert client.get("/api/v1/me/").status_code == 200
    user.status = "disabled"
    user.save()
    assert client.get("/api/v1/me/").status_code in (401, 403)


def test_me_requires_authentication():
    assert APIClient().get("/api/v1/me/").status_code in (401, 403)
