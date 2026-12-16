from types import SimpleNamespace

import pytest

from apps.core.tenant_context import tenant_context
from apps.workflows import permissions as wp
from apps.workflows import registry, services

CODE = "test.request"


@pytest.fixture
def wf(db, make_company, make_user, grant, api):
    company = make_company()
    calls = []
    registry.register(CODE, on_approved=lambda i: calls.append(("approved", i.target_id)),
                      on_rejected=lambda i: calls.append(("rejected", i.target_id)),
                      on_cancelled=lambda i: calls.append(("cancelled", i.target_id)))
    admin, requester, boss, boss2 = make_user(), make_user(), make_user(), make_user()
    grant(admin, company, [wp.DEFINITION_READ, wp.DEFINITION_MANAGE, wp.INSTANCE_READ, wp.TASK_ACT])
    for u in (requester, boss, boss2):
        grant(u, company, [wp.TASK_ACT])
    ctx = SimpleNamespace(company=company, calls=calls, admin=admin, requester=requester, boss=boss, boss2=boss2)
    ctx.T = lambda: tenant_context(company.id)
    ctx.client = lambda user: api(user, company)

    def define(steps, code=CODE):
        with tenant_context(company.id):
            return services.create_definition(actor=admin, code=code, label="Test", steps=steps)

    def start(target_id=1, context=None, who=None):
        with tenant_context(company.id):
            return services.start(code=CODE, target_type="thing", target_id=target_id, requester=who or requester, context=context or {})

    def task_of(instance, user):
        with tenant_context(company.id):
            return instance.tasks.filter(status="pending").get()

    ctx.define, ctx.start, ctx.task_of = define, start, task_of
    ctx.by_user = lambda u: {"approver_kind": "user", "approver_user": str(u.public_id)}

    # --- hiérarchie : employés liés aux comptes, avec responsable (N+1) ---
    org = {}

    def set_manager(user, manager_user):
        """Crée (si besoin) les dossiers employé de `user` et de son responsable, avec une affectation ouverte."""
        from datetime import date

        from apps.employees import services as emp
        from apps.organization import services as orgs
        from apps.tenants import services as tenant_services

        with tenant_context(company.id):
            if not org:
                org["hq"] = tenant_services.create_establishment(code="HQ", name="Siège")
                org["dept"] = orgs.create_department(code="D1", name="Dept")
                org["pos"] = orgs.create_position(code="P1", title="Poste")

            def employee(u, manager=None):
                key = f"e{u.id}"
                if key in org:
                    return org[key]
                e = emp.create_employee(matricule=f"M{u.id}", first_name="A", last_name=f"N{u.id}")
                emp.hire(e, hire_date=date(2025, 1, 6))
                e.refresh_from_db()
                emp.activate(e)
                emp.link_user(e, user=u)
                e.refresh_from_db()
                emp.assign(e, establishment_public_id=org["hq"].public_id, department_public_id=org["dept"].public_id,
                           position_public_id=org["pos"].public_id, manager_public_id=manager.public_id if manager else None,
                           valid_from=date(2025, 1, 6))
                org[key] = e
                return e

            boss_e = employee(manager_user)
            employee(user, boss_e)

    ctx.set_manager = set_manager
    yield ctx
    registry.clear()
