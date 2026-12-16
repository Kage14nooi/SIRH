from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace

import pytest

from apps.core.exceptions import DomainError
from apps.core.models import OutboxEvent
from apps.core.tenant_context import tenant_context
from apps.employees import permissions as ep
from apps.employees import services as emp
from apps.leaves import permissions as lp
from apps.leaves import services
from apps.leaves.models import LeaveLedgerEntry
from apps.organization import services as org
from apps.tenants import services as tenant_services
from apps.workflows import permissions as wp
from apps.workflows import registry
from apps.workflows import services as wf

BASE = "/api/v1"
D = date
FUTURE = date.today() + timedelta(days=60)


@pytest.fixture
def lv(db, make_company, make_user, grant, api):
    company = make_company()
    registry.register(services.WORKFLOW_CODE, on_approved=services.on_approved, on_rejected=services.on_rejected,
                      on_cancelled=services.on_cancelled, describe=services.describe)
    admin, worker, boss, stranger = make_user(), make_user(), make_user(), make_user()
    own = [lp.REQUEST_CREATE, lp.REQUEST_READ, lp.BALANCE_READ, wp.TASK_ACT, ep.EMPLOYEE_READ]
    grant(admin, company, [lp.TYPE_READ, lp.TYPE_MANAGE, lp.BALANCE_MANAGE, lp.BALANCE_READ, lp.REQUEST_READ, ep.EMPLOYEE_READ, wp.DEFINITION_MANAGE])
    for u in (worker, boss, stranger):
        grant(u, company, own)
    with tenant_context(company.id):
        hq = tenant_services.create_establishment(code="HQ", name="Siège")
        dept = org.create_department(code="D1", name="Dept")
        pos = org.create_position(code="P1", title="Poste")
        annual = services.create_type(code="CP", label="Congé annuel")
        free = services.create_type(code="ABS", label="Absence", requires_balance=False)

        def make_emp(matricule, user, manager=None):
            e = emp.create_employee(matricule=matricule, first_name="A", last_name=matricule)
            emp.hire(e, hire_date=D(2025, 1, 6))
            e.refresh_from_db()
            emp.activate(e)
            emp.link_user(e, user=user)
            e.refresh_from_db()
            emp.assign(e, establishment_public_id=hq.public_id, department_public_id=dept.public_id, position_public_id=pos.public_id,
                       manager_public_id=manager.public_id if manager else None, valid_from=D(2025, 1, 6))
            return e

        boss_e = make_emp("B1", boss)
        worker_e = make_emp("W1", worker, manager=boss_e)
        stranger_e = make_emp("S1", stranger)
        wf.create_definition(actor=admin, code=services.WORKFLOW_CODE, label="Congés", steps=[{"approver_kind": "manager"}])
    ctx = SimpleNamespace(company=company, admin=admin, worker=worker, boss=boss, stranger=stranger, annual=annual, free=free,
                          worker_e=worker_e, boss_e=boss_e, stranger_e=stranger_e)
    ctx.T = lambda: tenant_context(company.id)
    ctx.client = lambda u: api(u, company)

    def credit(days="20", employee=None):
        with ctx.T():
            services.adjust_balance(actor=admin, employee_public_id=(employee or worker_e).public_id, leave_type_public_id=annual.public_id,
                                    days=Decimal(days), reason="Acquis")

    def ask(days="3", start=FUTURE, ltype=None, user=None, end=None):
        end = end or start + timedelta(days=int(Decimal(days)) - 1 if Decimal(days) >= 1 else 0)
        return ctx.client(user or worker).post(f"{BASE}/leaves/requests/", {
            "leave_type": str((ltype or annual).public_id), "start_date": str(start), "end_date": str(end), "days": days}, format="json")

    def available(employee=None):
        with ctx.T():
            return services.available((employee or worker_e).id, annual.id)

    ctx.credit, ctx.ask, ctx.available = credit, ask, available
    yield ctx
    registry.clear()


def pending_task(lv, request_public_id):
    from apps.leaves.models import LeaveRequest
    with lv.T():
        return LeaveRequest.objects.get(public_id=request_public_id).workflow_instance.tasks.get(status="pending")


def test_full_flow_manager_approves_and_balance_is_debited(lv):
    lv.credit("20")
    r = lv.ask("3")
    assert r.status_code == 201, r.data
    assert r.data["status"] == "pending" and lv.available() == Decimal("17")  # jours réservés
    tasks = lv.client(lv.boss).get(f"{BASE}/workflows/tasks/")
    assert len(tasks.data["results"]) == 1
    ok = lv.client(lv.boss).post(f"{BASE}/workflows/tasks/{tasks.data['results'][0]['id']}/approve/")
    assert ok.status_code == 200
    with lv.T():
        assert services.balance(lv.worker_e.id, lv.annual.id) == Decimal("17")
        assert list(LeaveLedgerEntry.objects.filter(kind="debit").values_list("days", flat=True)) == [Decimal("-3.00")]
    assert lv.client(lv.worker).get(f"{BASE}/leaves/requests/").data["results"][0]["status"] == "approved"


def test_rejection_releases_reserved_days(lv):
    lv.credit("20")
    r = lv.ask("5")
    tid = lv.client(lv.boss).get(f"{BASE}/workflows/tasks/").data["results"][0]["id"]
    assert lv.client(lv.boss).post(f"{BASE}/workflows/tasks/{tid}/reject/").status_code == 200
    assert lv.available() == Decimal("20")
    with lv.T():
        assert not LeaveLedgerEntry.objects.filter(kind="debit").exists()
    assert lv.client(lv.worker).get(f"{BASE}/leaves/requests/?status=rejected").data["count"] == 1
    assert r.data["status"] == "pending"  # état au moment de la pose


def test_insufficient_balance_overlap_and_invalid_days(lv):
    lv.credit("2")
    assert lv.ask("3").data["code"] == "leaves.insufficient_balance"
    assert lv.ask("2").status_code == 201
    assert lv.ask("1", start=FUTURE + timedelta(days=1)).data["code"] == "leaves.overlap"
    assert lv.ask("0.3", start=FUTURE + timedelta(days=30), end=FUTURE + timedelta(days=30)).data["code"] == "leaves.days_invalid"
    assert lv.ask("4", start=FUTURE + timedelta(days=30), end=FUTURE + timedelta(days=31)).data["code"] == "leaves.days_invalid"
    assert lv.ask("1", start=FUTURE + timedelta(days=40), end=FUTURE + timedelta(days=39)).data["code"] == "leaves.dates_invalid"


def test_type_without_balance_needs_no_credit_and_is_not_debited(lv):
    r = lv.ask("1", ltype=lv.free)
    assert r.status_code == 201, r.data
    tid = lv.client(lv.boss).get(f"{BASE}/workflows/tasks/").data["results"][0]["id"]
    lv.client(lv.boss).post(f"{BASE}/workflows/tasks/{tid}/approve/")
    with lv.T():
        assert not LeaveLedgerEntry.objects.exists()


def test_cancel_pending_releases_and_cancel_approved_reverses(lv):
    lv.credit("10")
    r = lv.ask("2")
    assert lv.client(lv.worker).post(f"{BASE}/leaves/requests/{r.data['id']}/cancel/").data["status"] == "cancelled"
    assert lv.available() == Decimal("10")
    r2 = lv.ask("2")
    tid = lv.client(lv.boss).get(f"{BASE}/workflows/tasks/").data["results"][0]["id"]
    lv.client(lv.boss).post(f"{BASE}/workflows/tasks/{tid}/approve/")
    assert lv.available() == Decimal("8")
    assert lv.client(lv.worker).post(f"{BASE}/leaves/requests/{r2.data['id']}/cancel/").data["status"] == "cancelled"
    assert lv.available() == Decimal("10")  # écriture inverse, rien n'est effacé
    with lv.T():
        assert set(LeaveLedgerEntry.objects.values_list("kind", flat=True)) == {"credit", "debit", "reversal"}


def test_cannot_cancel_someone_elses_request(lv):
    lv.credit("10")
    r = lv.ask("1")
    assert lv.client(lv.stranger).post(f"{BASE}/leaves/requests/{r.data['id']}/cancel/").status_code == 404


def test_no_manager_means_request_is_refused_and_rolled_back(lv):
    r = lv.ask("1", ltype=lv.free, user=lv.boss)  # le responsable n'a pas de N+1
    assert r.status_code == 400 and r.data["code"] == "workflows.no_approver"
    from apps.leaves.models import LeaveRequest
    with lv.T():
        assert not LeaveRequest.objects.exists()


def test_request_requires_linked_active_employee_and_permission(lv, make_user, grant):
    loner = make_user()
    grant(loner, lv.company, [lp.REQUEST_CREATE])
    assert lv.ask("1", ltype=lv.free, user=loner).data["code"] == "leaves.no_employee"
    nobody = make_user()
    grant(nobody, lv.company, [])
    assert lv.ask("1", ltype=lv.free, user=nobody).status_code == 403


def test_visibility_is_scoped_and_isolated(lv, make_company, make_user, grant):
    lv.credit("10")
    lv.ask("1")
    assert lv.client(lv.admin).get(f"{BASE}/leaves/requests/").data["count"] == 1  # droit entreprise
    with lv.T():
        pass
    other_co, outsider = make_company(), make_user()
    grant(outsider, other_co, [lp.REQUEST_READ, lp.BALANCE_READ, ep.EMPLOYEE_READ])
    assert lv.client(outsider).get(f"{BASE}/leaves/requests/").status_code == 403  # aucun accès à cette entreprise
    assert lv.client(outsider).get(f"{BASE}/leaves/balances/").status_code == 403


def test_balance_adjust_rules_and_api(lv):
    c = lv.client(lv.admin)
    body = {"employee": str(lv.worker_e.public_id), "leave_type": str(lv.annual.public_id), "days": "12.5", "reason": "Acquis annuel"}
    r = c.post(f"{BASE}/leaves/balances/adjust/", body, format="json")
    assert r.status_code == 201 and Decimal(r.data[0]["available"]) == Decimal("12.5")
    assert c.post(f"{BASE}/leaves/balances/adjust/", {**body, "days": "-1"}, format="json").data["code"] == "leaves.days_invalid"
    assert c.post(f"{BASE}/leaves/balances/adjust/", {**body, "days": "1", "reason": " "}, format="json").status_code == 400
    assert lv.client(lv.worker).post(f"{BASE}/leaves/balances/adjust/", body, format="json").status_code == 403


def test_reason_never_reaches_outbox(lv):
    lv.credit("5")
    lv.client(lv.worker).post(f"{BASE}/leaves/requests/", {"leave_type": str(lv.annual.public_id), "start_date": str(FUTURE),
                              "end_date": str(FUTURE), "days": "1", "reason": "rendez-vous médical confidentiel"}, format="json")
    assert "médical" not in str(list(OutboxEvent.objects.values_list("payload", flat=True)))
    assert {"leave_request.created", "workflow.started"} <= set(OutboxEvent.objects.values_list("event_type", flat=True))


def _scoped(lv, make_user, scope):
    from apps.accounts.models import AccessRole, Membership, Permission, RolePermission
    user = make_user()
    with lv.T():
        role = AccessRole.objects.create(company=lv.company, name=f"scoped-{scope}-{user.id}")
        for code in (lp.REQUEST_READ, lp.BALANCE_READ, ep.EMPLOYEE_READ):
            RolePermission.objects.create(role=role, permission=Permission.objects.get(code=code))
        Membership.objects.create(company=lv.company, user=user, role=role, scope_type=scope, status="active")
    return user


def test_scoped_read_self_and_subordinates(lv, make_user):
    lv.credit("10")
    lv.ask("1")  # demande du travailleur, dont le responsable est `boss`
    lv.credit("5", employee=lv.stranger_e)
    # self : ne voit pas la demande du travailleur (404/absent), seulement les siennes (aucune)
    me_only = _scoped(lv, make_user, "self")
    assert lv.client(me_only).get(f"{BASE}/leaves/requests/").data["count"] == 0
    # subordinates : lié au dossier du responsable, voit les demandes de son équipe
    boss_scoped = _scoped(lv, make_user, "subordinates")
    with lv.T():
        lv.boss_e.user = None
        lv.boss_e.save(update_fields=["user"])
        emp.link_user(lv.boss_e, user=boss_scoped)
    assert lv.client(boss_scoped).get(f"{BASE}/leaves/requests/").data["count"] == 1
    bal = lv.client(boss_scoped).get(f"{BASE}/leaves/balances/").data
    assert {b["employee"] for b in bal} == {str(lv.worker_e.public_id), str(lv.boss_e.public_id)}  # équipe + soi, pas l'étranger


def test_my_requests_and_balances_need_only_self_service_right(lv, make_user, grant):
    lv.credit("10")
    lv.ask("2")
    # `worker` n'a QUE le droit de poser (pas de lecture à périmètre) : il voit ses propres données, jamais celles des autres
    only_self = make_user()
    grant(only_self, lv.company, [lp.REQUEST_CREATE])
    assert lv.client(only_self).get(f"{BASE}/leaves/requests/").status_code == 403
    assert lv.client(only_self).get(f"{BASE}/leaves/requests/mine/").data["count"] == 0
    assert lv.client(only_self).get(f"{BASE}/leaves/balances/mine/").data == []  # pas de dossier employé lié
    mine = lv.client(lv.worker).get(f"{BASE}/leaves/requests/mine/")
    assert mine.data["count"] == 1 and mine.data["results"][0]["status"] == "pending"
    assert lv.client(lv.worker).get(f"{BASE}/leaves/requests/mine/?status=approved").data["count"] == 0
    bal = lv.client(lv.worker).get(f"{BASE}/leaves/balances/mine/").data
    assert [(b["leave_type_code"], b["balance"], b["pending"], b["available"]) for b in bal] == [("CP", "10.00", "2.00", "8.00")]
    assert lv.client(lv.boss).get(f"{BASE}/leaves/requests/mine/").data["count"] == 0  # celles du travailleur ne fuient pas


def test_approver_sees_a_readable_summary_without_the_reason(lv):
    lv.credit("10")
    lv.client(lv.worker).post(f"{BASE}/leaves/requests/", {"leave_type": str(lv.annual.public_id), "start_date": str(FUTURE),
                              "end_date": str(FUTURE), "days": "1", "reason": "rendez-vous médical confidentiel"}, format="json")
    task = lv.client(lv.boss).get(f"{BASE}/workflows/tasks/").data["results"][0]
    assert task["summary"] == {"employee": "W1 A", "leave_type": "Congé annuel", "start_date": str(FUTURE), "end_date": str(FUTURE), "days": "1.00"}
    assert "médical" not in str(task)


def test_a_failing_summary_never_breaks_the_task_list(lv, monkeypatch):
    lv.credit("10")
    lv.ask("1")
    monkeypatch.setattr(services, "describe", lambda instance: 1 / 0)
    registry.register(services.WORKFLOW_CODE, on_approved=services.on_approved, on_rejected=services.on_rejected,
                      on_cancelled=services.on_cancelled, describe=services.describe)
    r = lv.client(lv.boss).get(f"{BASE}/workflows/tasks/")
    assert r.status_code == 200 and r.data["results"][0]["summary"] is None
