import time
from types import SimpleNamespace

import pytest
from django.conf import settings
from rest_framework.test import APIClient

from apps.accounts import totp, two_factor
from apps.accounts.models import User
from apps.core import crypto

PASSWORD = "S3cret-pass-xyz"
VERIFY = "/api/v1/auth/2fa/verify/"


@pytest.fixture
def clock(monkeypatch):
    """Avance l'horloge de 30 s par pas (un code TOTP ne sert qu'une fois par pas)."""
    state, real = SimpleNamespace(offset=0), time.time
    monkeypatch.setattr(time, "time", lambda: real() + state.offset)
    state.tick = lambda n=3: setattr(state, "offset", state.offset + 30 * n)
    return state


def code(secret):
    return totp.code_at(secret, totp.current_step())


@pytest.fixture
def user2fa(make_user, clock):
    user = make_user(email="two@example.test", password=PASSWORD)
    secret, _ = two_factor.begin_setup(user)
    recovery = two_factor.confirm_setup(user, code(secret))
    clock.tick()
    return SimpleNamespace(user=user, secret=secret, recovery=recovery)


def login(client, email="two@example.test", password=PASSWORD):
    return client.post("/api/v1/auth/login/", {"email": email, "password": password}, format="json")


def test_secret_is_encrypted_at_rest(make_user):
    user = make_user()
    secret, uri = two_factor.begin_setup(user)
    raw = bytes(User.objects.get(id=user.id).totp_secret_enc)
    assert secret.encode() not in raw and crypto.decrypt(raw) == secret
    assert uri.startswith("otpauth://totp/") and secret in uri


def test_setup_needs_valid_code_and_returns_recovery_codes(make_user, clock):
    user = make_user()
    secret, _ = two_factor.begin_setup(user)
    with pytest.raises(two_factor.TwoFactorInvalid):
        two_factor.confirm_setup(user, "000000")
    codes = two_factor.confirm_setup(user, code(secret))
    assert len(codes) == 8 and len(set(codes)) == 8
    user.refresh_from_db()
    assert user.totp_enabled
    stored = " ".join(user.recovery_codes.values_list("code_hash", flat=True))
    assert not any(c in stored for c in codes)  # seuls les hash sont stockés


def test_login_is_two_step(user2fa):
    client = APIClient()
    r = login(client)
    assert r.status_code == 202 and r.data == {"two_factor_required": True}
    assert client.get("/api/v1/me/").status_code in (401, 403)  # pas encore connecté
    assert client.post(VERIFY, {"code": code(user2fa.secret)}, format="json").status_code == 200
    me = client.get("/api/v1/me/")
    assert me.status_code == 200 and me.data["two_factor_enabled"] is True


def test_wrong_code_counts_toward_lockout(user2fa):
    client = APIClient()
    login(client)
    for _ in range(settings.LOGIN_MAX_FAILURES):
        r = client.post(VERIFY, {"code": "000000"}, format="json")
    assert r.status_code == 401
    r = client.post(VERIFY, {"code": code(user2fa.secret)}, format="json")
    assert r.status_code == 403 and r.data["code"] == "auth.account_locked"


def test_totp_code_cannot_be_replayed(user2fa):
    first = APIClient()
    login(first)
    c = code(user2fa.secret)
    assert first.post(VERIFY, {"code": c}, format="json").status_code == 200
    second = APIClient()
    login(second)
    assert second.post(VERIFY, {"code": c}, format="json").status_code == 401


def test_recovery_code_works_once(user2fa):
    rc = user2fa.recovery[0]
    a = APIClient()
    login(a)
    assert a.post(VERIFY, {"code": rc}, format="json").status_code == 200
    b = APIClient()
    login(b)
    assert b.post(VERIFY, {"code": rc}, format="json").status_code == 401


def test_verify_without_pending_login_is_refused():
    assert APIClient().post(VERIFY, {"code": "123456"}, format="json").status_code == 401


def test_pending_challenge_expires(user2fa, clock):
    client = APIClient()
    login(client)
    clock.offset += settings.TWO_FACTOR_CHALLENGE_SECONDS + 5
    assert client.post(VERIFY, {"code": code(user2fa.secret)}, format="json").status_code == 401


def test_disable_requires_password_and_code(user2fa, api, clock):
    client = api(user2fa.user)
    url = "/api/v1/auth/2fa/disable/"
    assert client.post(url, {"password": "faux", "code": code(user2fa.secret)}, format="json").status_code == 400
    assert client.post(url, {"password": PASSWORD, "code": "000000"}, format="json").status_code == 401
    clock.tick()  # le test précédent a consommé un échec, pas de pas : on avance par sécurité
    assert client.post(url, {"password": PASSWORD, "code": code(user2fa.secret)}, format="json").status_code == 200
    user2fa.user.refresh_from_db()
    assert not user2fa.user.totp_enabled and user2fa.user.totp_secret_enc is None
