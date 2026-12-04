import itertools

import pytest
from rest_framework.test import APIClient

from apps.accounts import services
from apps.accounts.models import AccessRole, Membership, RolePermission, User
from apps.core.tenant_context import tenant_context

_counter = itertools.count(1)


@pytest.fixture(autouse=True)
def clean_cache():
    """Compteurs de throttle et de verrouillage vivent en cache : isolation entre tests."""
    from django.core.cache import cache

    cache.clear()
    yield
    cache.clear()


@pytest.fixture(autouse=True)
def run_on_commit_immediately(monkeypatch):
    """Les tests sont enveloppés dans une transaction : on_commit ne se déclencherait jamais."""
    monkeypatch.setattr("django.db.transaction.on_commit", lambda func, using=None, robust=False: func())


@pytest.fixture
def make_user(db):
    def _make(email=None, password="S3cret-pass-xyz", status="active"):
        n = next(_counter)
        return User.objects.create_user(email or f"user{n}@example.test", password=password, status=status)

    return _make


@pytest.fixture
def make_company(db, make_user):
    """Entreprise avec rôles système et un administrateur."""

    def _make(name=None, country="MG", currency="MGA"):
        n = next(_counter)
        owner = make_user()
        company = services.onboard_company(
            owner=owner,
            name=name or f"Société {n}",
            country_code=country,
            payroll_currency_code=currency,
            default_language_code="fr",
            timezone="Indian/Antananarivo",
        )
        company.owner = owner
        return company

    return _make


@pytest.fixture
def grant(db):
    """Donne à `user` un rôle (avec exactement ces permissions) dans `company`."""

    def _grant(user, company, codes, status="active"):
        from apps.accounts.models import Permission

        services.sync_permission_catalog()
        with tenant_context(company.id):
            role = AccessRole.objects.create(company=company, name=f"role-{next(_counter)}")
            for code in codes:
                RolePermission.objects.create(role=role, permission=Permission.objects.get(code=code))
            return Membership.objects.create(company=company, user=user, role=role, status=status)

    return _grant


@pytest.fixture
def api(db):
    def _client(user=None, company=None):
        client = APIClient()
        if user is not None:
            client.force_login(user)
        if company is not None:
            client.credentials(HTTP_X_COMPANY_ID=str(company.public_id))
        return client

    return _client
