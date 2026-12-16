import pytest

from apps.accounts.models import AccessRole, Membership
from apps.core.exceptions import DomainError
from apps.core.models import OutboxEvent
from apps.workflows import permissions as wp
from apps.workflows import services
from apps.workflows.tests.conftest import CODE

BASE = "/api/v1/workflows"


def decide(wf, task, user, approve=True):
    with wf.T():
        return services.decide(task, actor=user, approve=approve)


def test_two_step_chain_approves_and_runs_handler(wf):
    wf.define([wf.by_user(wf.boss), wf.by_user(wf.boss2)])
    inst = wf.start()
    t1 = wf.task_of(inst, wf.boss)
    decide(wf, t1, wf.boss)
    assert wf.calls == []  # pas fini après la première étape
    t2 = wf.task_of(inst, wf.boss2)
    assert t2.assignee_user_id == wf.boss2.id
    decide(wf, t2, wf.boss2)
    inst.refresh_from_db()
    assert inst.status == "approved" and wf.calls == [("approved", 1)]


def test_reject_stops_chain_and_runs_handler(wf):
    wf.define([wf.by_user(wf.boss), wf.by_user(wf.boss2)])
    inst = wf.start()
    decide(wf, wf.task_of(inst, wf.boss), wf.boss, approve=False)
    inst.refresh_from_db()
    assert inst.status == "rejected" and wf.calls == [("rejected", 1)]
    with wf.T():
        assert not inst.tasks.filter(status="pending").exists()


def test_only_assignee_decides_and_never_the_requester(wf):
    wf.define([wf.by_user(wf.boss)])
    inst = wf.start()
    t = wf.task_of(inst, wf.boss)
    with pytest.raises(DomainError) as e:
        decide(wf, t, wf.boss2)
    assert e.value.detail.code == "workflows.not_assignee" if hasattr(e.value.detail, "code") else True
    assert wf.calls == []


def test_requester_cannot_be_the_approver(wf):
    wf.define([wf.by_user(wf.requester)])
    with pytest.raises(DomainError):
        wf.start()


def test_condition_skips_step_when_false_and_applies_when_true(wf):
    cond = {"field": "days", "op": "gt", "value": 5}
    wf.define([wf.by_user(wf.boss), {**wf.by_user(wf.boss2), "condition": cond}])
    short = wf.start(target_id=1, context={"days": 2})
    decide(wf, wf.task_of(short, wf.boss), wf.boss)
    short.refresh_from_db()
    assert short.status == "approved"  # étape 2 ignorée
    long = wf.start(target_id=2, context={"days": 9})
    decide(wf, wf.task_of(long, wf.boss), wf.boss)
    long.refresh_from_db()
    assert long.status == "in_progress" and long.current_position == 2


def test_invalid_condition_and_unknown_code_are_refused(wf):
    with pytest.raises(DomainError):
        wf.define([{**wf.by_user(wf.boss), "condition": {"field": "x", "op": "eval", "value": 1}}])
    with pytest.raises(DomainError):
        wf.define([wf.by_user(wf.boss)], code="not.registered")
    with pytest.raises(DomainError):
        wf.define([])


def test_new_version_does_not_change_running_requests(wf):
    v1 = wf.define([wf.by_user(wf.boss)])
    inst = wf.start()
    v2 = wf.define([wf.by_user(wf.boss2)])
    assert (v1.version, v2.version) == (1, 2)
    inst.refresh_from_db()
    assert inst.definition_id == v1.id
    decide(wf, wf.task_of(inst, wf.boss), wf.boss)  # l'ancien circuit continue
    inst.refresh_from_db()
    assert inst.status == "approved"
    assert wf.start(target_id=9).definition_id == v2.id


def test_only_one_open_request_per_target(wf):
    wf.define([wf.by_user(wf.boss)])
    wf.start(target_id=5)
    with pytest.raises(DomainError):
        wf.start(target_id=5)


def test_cancel_by_requester_only(wf):
    wf.define([wf.by_user(wf.boss)])
    inst = wf.start()
    with wf.T():
        with pytest.raises(DomainError):
            services.cancel(inst, actor=wf.boss)
        services.cancel(inst, actor=wf.requester)
    inst.refresh_from_db()
    assert inst.status == "cancelled" and wf.calls == [("cancelled", 1)]
    with wf.T():
        assert not inst.tasks.filter(status="pending").exists()


def test_manager_step_without_manager_is_refused(wf):
    wf.define([{"approver_kind": "manager"}])
    with pytest.raises(DomainError):
        wf.start()


def test_role_step_any_active_member_decides(wf, make_user):
    other = make_user()
    with wf.T():
        role = AccessRole.objects.create(company=wf.company, name="valideurs")
        Membership.objects.create(company=wf.company, user=wf.boss, role=role, status="active")
    wf.define([{"approver_kind": "role", "approver_role": role.id}])
    inst = wf.start()
    t = wf.task_of(inst, wf.boss)
    with pytest.raises(DomainError):
        decide(wf, t, other)
    decide(wf, t, wf.boss)
    inst.refresh_from_db()
    assert inst.status == "approved"


def test_transitions_are_in_outbox_without_comment_text(wf):
    wf.define([wf.by_user(wf.boss)])
    inst = wf.start()
    with wf.T():
        services.decide(wf.task_of(inst, wf.boss), actor=wf.boss, approve=True, comment="secret médical")
    types = set(OutboxEvent.objects.values_list("event_type", flat=True))
    assert {"workflow.started", "workflow_task.approved", "workflow.approved"} <= types
    assert "secret médical" not in str(list(OutboxEvent.objects.values_list("payload", flat=True)))


# ------------------------------------------------------------------------------------------ API

def test_api_task_flow_and_isolation(wf, make_company, make_user, grant):
    wf.define([wf.by_user(wf.boss)])
    inst = wf.start()
    r = wf.client(wf.boss).get(f"{BASE}/tasks/")
    assert r.status_code == 200 and len(r.data["results"]) == 1
    tid = r.data["results"][0]["id"]
    # un autre utilisateur de l'entreprise : 404, la tâche n'existe pas pour lui
    assert wf.client(wf.boss2).post(f"{BASE}/tasks/{tid}/approve/").status_code == 404
    # un utilisateur d'une AUTRE entreprise : refus ou 404, jamais de fuite
    other_co, outsider = make_company(), make_user()
    grant(outsider, other_co, [wp.TASK_ACT])
    from rest_framework.test import APIClient  # noqa: F401
    assert wf.client(outsider).get(f"{BASE}/tasks/").status_code in (401, 403, 404)
    r = wf.client(wf.boss).post(f"{BASE}/tasks/{tid}/approve/", {"comment": "ok"}, format="json")
    assert r.status_code == 200 and r.data["status"] == "approved"
    assert wf.client(wf.boss).post(f"{BASE}/tasks/{tid}/approve/").status_code == 400  # déjà traitée


def test_api_requires_permissions(wf, make_user, grant):
    nobody = make_user()
    grant(nobody, wf.company, [])
    assert wf.client(nobody).get(f"{BASE}/definitions/").status_code == 403
    assert wf.client(nobody).get(f"{BASE}/tasks/").status_code == 403
    assert wf.client(wf.boss).post(f"{BASE}/definitions/", {"code": CODE, "label": "x", "steps": [{"approver_kind": "manager"}]}, format="json").status_code == 403


def test_api_create_definition_and_list_instances(wf):
    r = wf.client(wf.admin).post(f"{BASE}/definitions/", {"code": CODE, "label": "Circuit",
                                 "steps": [{"approver_kind": "user", "approver_user": str(wf.boss.public_id), "label": "N+1"}]}, format="json")
    assert r.status_code == 201 and r.data["version"] == 1 and r.data["steps"][0]["label"] == "N+1"
    inst = wf.start()
    assert len(wf.client(wf.admin).get(f"{BASE}/instances/").data["results"]) == 1       # droit instance.read : tout
    assert len(wf.client(wf.requester).get(f"{BASE}/instances/").data["results"]) == 1   # le sien
    assert len(wf.client(wf.boss2).get(f"{BASE}/instances/").data["results"]) == 0       # rien à voir
    assert wf.client(wf.requester).post(f"{BASE}/instances/{inst.public_id}/cancel/").status_code == 200


def test_numeric_conditions_are_exact_decimal_and_accept_numbers_as_text(wf):
    wf.define([wf.by_user(wf.boss), {**wf.by_user(wf.boss2), "condition": {"field": "days", "op": "gte", "value": 2.5}}])
    short = wf.start(target_id=1, context={"days": "2.4"})
    decide(wf, wf.task_of(short, wf.boss), wf.boss)
    short.refresh_from_db()
    assert short.status == "approved"
    edge = wf.start(target_id=2, context={"days": "2.50"})
    decide(wf, wf.task_of(edge, wf.boss), wf.boss)
    edge.refresh_from_db()
    assert edge.status == "in_progress"  # 2,50 >= 2,5 : seconde étape requise
