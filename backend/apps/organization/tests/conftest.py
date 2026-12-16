from types import SimpleNamespace

import pytest

from apps.core.tenant_context import tenant_context
from apps.organization import permissions as op
from apps.tenants import services as tenant_services


@pytest.fixture
def org(db, make_company, make_user, grant, api):
    company = make_company()
    with tenant_context(company.id):
        establishment = tenant_services.create_establishment(code="HQ", name="Siège")
    admin, reader = make_user(), make_user()
    grant(admin, company, [c for c, _ in op.CATALOG])
    grant(reader, company, [op.DEPARTMENT_READ, op.POSITION_READ])
    ctx = SimpleNamespace(company=company, establishment=establishment, admin=admin, reader=reader)
    ctx.T = lambda: tenant_context(company.id)
    ctx.client = lambda user=None: api(user or admin, company)
    return ctx
