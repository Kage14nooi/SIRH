from datetime import date
from types import SimpleNamespace

import pytest

from apps.accounts.models import AccessRole, Membership, Permission, RolePermission
from apps.core.tenant_context import tenant_context
from apps.employees import permissions as ep
from apps.organization import permissions as op
from apps.organization import services as org_services
from apps.tenants import services as tenant_services

BASE = "/api/v1/employees"
D = date


@pytest.fixture
def hr(db, make_company, make_user, grant, api):
    company = make_company()
    with tenant_context(company.id):
        hq = tenant_services.create_establishment(code="HQ", name="Siège")
        tana = tenant_services.create_establishment(code="TNR", name="Antananarivo")
        dept_rh = org_services.create_department(code="rh", name="RH")
        dept_it = org_services.create_department(code="it", name="IT")
        dept_it_dev = org_services.create_department(code="it-dev", name="Dev", parent_public_id=dept_it.public_id)
        dev = org_services.create_position(code="DEV", title="Développeur")
        inactive_pos = org_services.create_position(code="OLD", title="Ancien")
        org_services.update_position(inactive_pos, is_active=False)
    admin = make_user()
    grant(admin, company, [c for c, _ in ep.CATALOG] + [op.DEPARTMENT_READ])
    ctx = SimpleNamespace(company=company, hq=hq, tana=tana, rh=dept_rh, it=dept_it, dev_dept=dept_it_dev, dev=dev,
                          old_pos=inactive_pos, admin=admin)
    ctx.T = lambda: tenant_context(company.id)
    ctx.client = lambda user=None: api(user or admin, company)

    def new(client=None, matricule=None, **kw):
        c = client or ctx.client()
        n = len(c.get(f"{BASE}/").data["results"]) + 1
        body = {"matricule": matricule or f"M{n:04d}", "first_name": kw.pop("first_name", "Jean"), "last_name": kw.pop("last_name", f"Nom{n}"), **kw}
        r = c.post(f"{BASE}/", body, format="json")
        assert r.status_code == 201, r.data
        return r.data

    def onboard(matricule, dept=None, est=None, manager=None, start=D(2026, 1, 5), **kw):
        """Employé embauché, actif et affecté."""
        c = ctx.client()
        e = new(c, matricule=matricule, **kw)
        assert c.post(f"{BASE}/{e['id']}/hire/", {"hire_date": start.isoformat()}, format="json").status_code == 200
        assert c.post(f"{BASE}/{e['id']}/activate/").status_code == 200
        r = c.post(f"{BASE}/{e['id']}/assignments/", {"establishment": str((est or ctx.hq).public_id), "department": str((dept or ctx.rh).public_id),
                                                       "position": str(ctx.dev.public_id), "manager": manager, "valid_from": start.isoformat()}, format="json")
        assert r.status_code == 201, r.data
        return e

    def scoped_user(scope, codes=(ep.EMPLOYEE_READ,), establishment=None, department=None):
        user = make_user()
        with tenant_context(company.id):
            role = AccessRole.objects.create(company=company, name=f"scoped-{scope}-{user.id}")
            for code in codes:
                RolePermission.objects.create(role=role, permission=Permission.objects.get(code=code))
            Membership.objects.create(company=company, user=user, role=role, scope_type=scope, status="active",
                                      establishment=establishment, department_id=getattr(department, "id", None))
        return user

    ctx.new, ctx.onboard, ctx.scoped_user = new, onboard, scoped_user
    return ctx
