import pytest

from apps.core.tenant_context import TenantNotSet, tenant_context
from apps.tenants.models import Establishment


def test_manager_fails_closed_without_tenant(make_company):
    make_company()
    with pytest.raises(TenantNotSet):
        list(Establishment.objects.all())


def test_manager_filters_by_current_tenant(make_company):
    a, b = make_company(), make_company()
    with tenant_context(a.id):
        Establishment.objects.create(code="A1", name="Site A")
    with tenant_context(b.id):
        Establishment.objects.create(code="B1", name="Site B")
        assert [e.code for e in Establishment.objects.all()] == ["B1"]
    with tenant_context(a.id):
        assert [e.code for e in Establishment.objects.all()] == ["A1"]


def test_company_is_taken_from_context(make_company):
    a = make_company()
    with tenant_context(a.id):
        e = Establishment.objects.create(code="X", name="X")
    assert e.company_id == a.id


def test_cross_tenant_write_is_refused(make_company):
    a, b = make_company(), make_company()
    with tenant_context(a.id):
        with pytest.raises(PermissionError):
            Establishment(company=b, code="Z", name="Z").save()


def test_same_code_allowed_in_different_tenants(make_company):
    a, b = make_company(), make_company()
    for c in (a, b):
        with tenant_context(c.id):
            Establishment.objects.create(code="HQ", name="Siège")
