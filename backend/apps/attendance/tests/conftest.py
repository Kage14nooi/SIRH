"""Fixtures du pointage. Un « terminal » est simulé : il signe ses requêtes avec son secret, comme un vrai."""
import itertools
import json
import time
import uuid
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest
from rest_framework.test import APIClient

from apps.attendance import device_auth, device_services
from apps.attendance import permissions as ap
from apps.core.tenant_context import tenant_context
from apps.tenants import services as tenant_services

UTC = timezone.utc
INGEST = "/api/v1/attendance/ingest/"
ALL_ADMIN = [ap.DEVICE_READ, ap.DEVICE_MANAGE, ap.EVENT_READ, ap.PRESENCE_READ, ap.ANOMALY_READ, ap.ANOMALY_RESOLVE,
             ap.CORRECTION_REQUEST, ap.POLICY_MANAGE, ap.CONSENT_MANAGE]
_serial = itertools.count(1)


def iso(day=2, h=8, m=0, s=0, month=3):
    return datetime(2026, month, day, h, m, s, tzinfo=UTC).isoformat().replace("+00:00", "Z")


def ev(user="42", ts=None, direction="in", method="card", **extra):
    return {"user_id": user, "timestamp": ts or iso(), "direction": direction, "method": method, **extra}


def body_of(*events, basis="utc", device_now=None):
    payload = {"time_basis": basis, "events": list(events)}
    if device_now:
        payload["device_now"] = device_now
    return payload


def signed_headers(device, secret, raw: bytes, *, ts=None, nonce=None):
    ts = int(time.time()) if ts is None else ts
    nonce = nonce or uuid.uuid4().hex
    return {"HTTP_X_DEVICE_ID": str(device.public_id), "HTTP_X_TIMESTAMP": str(ts), "HTTP_X_NONCE": nonce,
            "HTTP_X_SIGNATURE": device_auth.sign(secret, ts, nonce, raw)}


@pytest.fixture
def att(db, make_company, make_user, grant, api):
    company = make_company()  # pays MG, fuseau Indian/Antananarivo (UTC+3)
    with tenant_context(company.id):
        establishment = tenant_services.create_establishment(code="HQ", name="Siège")
    admin, approver, reader = make_user(), make_user(), make_user()
    grant(admin, company, ALL_ADMIN)
    grant(approver, company, [ap.CORRECTION_APPROVE, ap.EVENT_READ, ap.PRESENCE_READ, ap.ANOMALY_READ])
    grant(reader, company, [ap.DEVICE_READ])
    ctx = SimpleNamespace(company=company, establishment=establishment, admin=admin, approver=approver, reader=reader)

    def T():
        return tenant_context(company.id)

    def register(name=None, activate=True, **kw):
        n = next(_serial)
        params = dict(name=name or f"Terminal {n}", vendor="generic_json", model="X1", serial_number=f"SN-{n:05d}", transport="push")
        params.update(kw)
        with T():
            device, secret = device_services.register_device(actor=admin, establishment=params.pop("establishment", establishment), **params)
            if activate:
                device_services.set_status(actor=admin, device=device, status="active")
                device.refresh_from_db()
        return device, secret

    def post(device, secret, payload, *, raw=None, client=None, **header_kw):
        if "ts" not in header_kw and getattr(ctx, "clock", None):  # horloge figée : signer à l'heure figée
            header_kw["ts"] = int(ctx.clock.current.timestamp())
        raw = raw if raw is not None else json.dumps(payload).encode()
        client = client or APIClient()
        return client.post(INGEST, data=raw, content_type="application/json", **signed_headers(device, secret, raw, **header_kw))

    def map_user(device, terminal_user, employee_ref):
        with T():
            return device_services.map_user(actor=admin, device=device, terminal_user_id=terminal_user, employee_ref=employee_ref)

    def client_for(user, company_obj=None):
        return api(user, company_obj or company)

    ctx.T, ctx.register, ctx.post, ctx.map_user, ctx.client_for = T, register, post, map_user, client_for
    return ctx


@pytest.fixture
def terminal(att):
    """Un terminal actif, avec le salarié 42 associé au salarié interne 1001."""
    device, secret = att.register()
    att.map_user(device, "42", 1001)
    return SimpleNamespace(device=device, secret=secret, post=lambda payload, **kw: att.post(device, secret, payload, **kw))


class Clock:
    """Horloge figée : `timezone.now()` renvoie `current` tant que le test ne l'avance pas (déterminisme des tests)."""

    def __init__(self, current):
        self.current = current

    def set(self, dt):
        self.current = dt

    def advance(self, **kw):
        from datetime import timedelta

        self.current += timedelta(**kw)


@pytest.fixture
def clock(att, monkeypatch):
    from django.utils import timezone as dj_timezone

    c = Clock(datetime(2026, 3, 2, 18, 0, 0, tzinfo=UTC))  # 21:00 à Madagascar, le 2 mars
    monkeypatch.setattr(dj_timezone, "now", lambda: c.current)
    att.clock = c
    return c
