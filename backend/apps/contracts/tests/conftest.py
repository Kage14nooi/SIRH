from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import pytest

from apps.accounts.models import AccessRole, Membership, Permission, RolePermission
from apps.contracts import permissions as cp
from apps.contracts import services
from apps.core.tenant_context import tenant_context
from apps.employees import permissions as ep
from apps.employees import services as emp
from apps.tenants import services as tenant_services

BASE = "/api/v1"
D = date


@pytest.fixture
def ct(db, make_company, make_user, grant, api):
    company = make_company()
    with tenant_context(company.id):
        hq = tenant_services.create_establishment(code="HQ", name="Siège")
        cdi = services.create_type(code="CDI", label="Durée indéterminée")
        cdd = services.create_type(code="CDD", label="Durée déterminée", is_fixed_term=True)
    creator, approver, reader = make_user(), make_user(), make_user()
    base = [cp.TYPE_READ, cp.TYPE_MANAGE, cp.CONTRACT_READ, cp.CONTRACT_MANAGE, cp.SALARY_READ, cp.SALARY_MANAGE, ep.EMPLOYEE_READ]
    grant(creator, company, base)
    grant(approver, company, [cp.CONTRACT_APPROVE, cp.CONTRACT_READ, cp.SALARY_READ, ep.EMPLOYEE_READ])
    grant(reader, company, [cp.CONTRACT_READ, ep.EMPLOYEE_READ])
    ctx = SimpleNamespace(company=company, hq=hq, cdi=cdi, cdd=cdd, creator=creator, approver=approver, reader=reader)
    ctx.T = lambda: tenant_context(company.id)
    ctx.client = lambda user=None: api(user or creator, company)

    def employee(matricule="E1", hired=D(2026, 1, 5), active=True):
        with tenant_context(company.id):
            e = emp.create_employee(matricule=matricule, first_name="Jean", last_name=matricule)
            if hired:
                emp.hire(e, hire_date=hired)
                e.refresh_from_db()
                if active:
                    emp.activate(e)
                    e.refresh_from_db()
            return e

    def body(e, ctype=None, **kw):
        return {"employee": str(e.public_id), "establishment": str(hq.public_id), "contract_type": str((ctype or cdi).public_id),
                "start_date": "2026-01-05", **kw}

    def draft(e, ctype=None, client=None, **kw):
        r = (client or ctx.client()).post(f"{BASE}/contracts/", body(e, ctype, **kw), format="json")
        assert r.status_code == 201, r.data
        return r.data

    def salary(cid, amount="1500000", unit="month", start="2026-01-05", client=None, **kw):
        return (client or ctx.client()).post(f"{BASE}/contracts/{cid}/salaries/", {"base_amount": amount, "period_unit": unit, "valid_from": start, **kw}, format="json")

    def active(e, **kw):
        c = draft(e, **kw)
        assert salary(c["id"]).status_code == 201
        r = ctx.client(approver).post(f"{BASE}/contracts/{c['id']}/activate/")
        assert r.status_code == 200, r.data
        return r.data

    def scoped_user(scope, codes=(cp.CONTRACT_READ, ep.EMPLOYEE_READ)):
        user = make_user()
        with tenant_context(company.id):
            role = AccessRole.objects.create(company=company, name=f"scoped-{scope}-{user.id}")
            for code in codes:
                RolePermission.objects.create(role=role, permission=Permission.objects.get(code=code))
            Membership.objects.create(company=company, user=user, role=role, scope_type=scope, status="active")
        return user

    ctx.employee, ctx.draft, ctx.salary, ctx.active, ctx.scoped_user = employee, draft, salary, active, scoped_user
    ctx.Decimal = Decimal
    return ctx
