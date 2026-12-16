from types import SimpleNamespace

import pytest

from apps.accounts import permissions as acc_perms
from apps.core import events, permission_registry
from apps.core.models import OutboxEvent
from apps.core.relay import relay_pending
from apps.core.tenant_context import tenant_context
from apps.notifications import permissions as np
from apps.notifications.handlers import notify_from_outbox
from apps.notifications.models import Notification
from apps.workflows import permissions as wp
from apps.workflows import registry
from apps.workflows import services as wf

BASE = "/api/v1/notifications"


@pytest.fixture
def nt(db, make_company, make_user, grant, api):
    company = make_company()
    alice, bob, outsider = make_user(), make_user(), make_user()
    grant(alice, company, [np.INBOX_USE])
    grant(bob, company, [np.INBOX_USE])
    other = make_company()
    grant(outsider, other, [np.INBOX_USE])
    ctx = SimpleNamespace(company=company, other=other, alice=alice, bob=bob, outsider=outsider)
    ctx.T = lambda: tenant_context(company.id)
    ctx.client = lambda u: api(u, company)

    def emit(notify, event_type="workflow_task.assigned", **extra):
        with ctx.T():
            return events.publish(event_type, aggregate_type="workflow_task", aggregate_id=1, changes={"notify": notify, **extra})

    ctx.emit = emit
    return ctx


def mine(nt, user):
    return Notification.unscoped.filter(user=user, company_id=nt.company.id)


def test_event_creates_notifications_for_active_members_only(nt):
    nt.emit([nt.alice.id, nt.outsider.id, 999999], code="leave.request", target_type="leave_request", target_id=7, step=1)
    relay_pending()
    assert mine(nt, nt.alice).count() == 1
    n = mine(nt, nt.alice).get()
    assert n.kind == "workflow_task.assigned" and n.params == {"code": "leave.request", "target_type": "leave_request", "target_id": 7, "step": 1}
    assert not Notification.unscoped.filter(user=nt.outsider).exists()  # membre d'une autre entreprise : jamais notifié


def test_replaying_an_event_never_duplicates(nt):
    ev = nt.emit([nt.alice.id])
    notify_from_outbox(ev)
    notify_from_outbox(ev)
    assert mine(nt, nt.alice).count() == 1


def test_only_whitelisted_params_are_copied(nt):
    nt.emit([nt.alice.id], code="x", iban="MG46 SECRET", comment="texte privé")
    relay_pending()
    assert mine(nt, nt.alice).get().params == {"code": "x"}


def test_events_without_recipients_or_tenant_do_nothing(nt):
    nt.emit([])
    events.publish("platform.thing", aggregate_type="t", aggregate_id=1, changes={"notify": [nt.alice.id]}, company_id=None)
    relay_pending()
    assert not Notification.unscoped.exists()


def test_inbox_api_is_personal(nt):
    nt.emit([nt.alice.id, nt.bob.id])
    relay_pending()
    r = nt.client(nt.alice).get(f"{BASE}/")
    assert r.status_code == 200 and len(r.data["results"]) == 1
    assert nt.client(nt.alice).get(f"{BASE}/unread-count/").data == {"unread": 1}
    bob_id = nt.client(nt.bob).get(f"{BASE}/").data["results"][0]["id"]
    assert nt.client(nt.alice).post(f"{BASE}/{bob_id}/read/").status_code == 404  # la notification d'un autre
    nid = r.data["results"][0]["id"]
    assert nt.client(nt.alice).post(f"{BASE}/{nid}/read/").data["read_at"] is not None
    assert nt.client(nt.alice).get(f"{BASE}/unread-count/").data == {"unread": 0}
    assert nt.client(nt.alice).get(f"{BASE}/?unread=1").data["results"] == []
    assert nt.client(nt.bob).get(f"{BASE}/unread-count/").data == {"unread": 1}  # celle de Bob est intacte


def test_read_all_only_touches_my_notifications(nt):
    nt.emit([nt.alice.id, nt.bob.id])
    nt.emit([nt.alice.id], event_type="workflow.approved")
    relay_pending()
    assert nt.client(nt.alice).post(f"{BASE}/read-all/").data == {"unread": 0}
    assert nt.client(nt.alice).get(f"{BASE}/unread-count/").data == {"unread": 0}
    assert nt.client(nt.bob).get(f"{BASE}/unread-count/").data == {"unread": 1}


def test_api_requires_permission_and_tenant_membership(nt, make_user, grant):
    nobody = make_user()
    grant(nobody, nt.company, [])
    assert nt.client(nobody).get(f"{BASE}/").status_code == 403
    assert nt.client(nt.outsider).get(f"{BASE}/").status_code == 403  # pas membre de cette entreprise


def test_employee_role_gets_self_service_codes_and_nothing_sensitive():
    codes = set(acc_perms.system_roles()[acc_perms.EMPLOYEE_ROLE])
    assert {np.INBOX_USE, wp.TASK_ACT, "leaves.request.create", "leaves.type.read"} <= codes
    assert not (codes & set(permission_registry.sensitive_codes()))
    assert not any(c.endswith((".manage", ".approve")) for c in codes)


def test_registry_refuses_sensitive_or_unknown_employee_codes():
    with pytest.raises(ValueError):
        permission_registry.register("zz", [("zz.a", "a")], sensitive=("zz.a",), employee=("zz.a",))
    with pytest.raises(ValueError):
        permission_registry.register("zz", [("zz.a", "a")], employee=("zz.b",))


def test_end_to_end_workflow_notifies_approver_then_requester(nt, make_user, grant):
    registry.register("e2e.req", on_approved=lambda i: None, on_rejected=lambda i: None, on_cancelled=lambda i: None)
    try:
        admin, approver = make_user(), nt.bob
        grant(admin, nt.company, [wp.DEFINITION_MANAGE])
        with nt.T():
            wf.create_definition(actor=admin, code="e2e.req", label="E2E", steps=[{"approver_kind": "user", "approver_user": str(approver.public_id)}])
            inst = wf.start(code="e2e.req", target_type="thing", target_id=3, requester=nt.alice)
        relay_pending()
        assert [n.kind for n in mine(nt, approver)] == ["workflow_task.assigned"]
        assert not mine(nt, nt.alice).exists()
        with nt.T():
            wf.decide(inst.tasks.get(), actor=approver, approve=True)
        relay_pending()
        assert [n.kind for n in mine(nt, nt.alice)] == ["workflow.approved"]
        assert OutboxEvent.objects.filter(status="failed").count() == 0
    finally:
        registry.clear()


def test_refused_registration_leaves_no_trace():
    with pytest.raises(ValueError):
        permission_registry.register("zz", [("zz.a", "a")], employee=("zz.b",))
    assert "zz.a" not in permission_registry.all_codes()
