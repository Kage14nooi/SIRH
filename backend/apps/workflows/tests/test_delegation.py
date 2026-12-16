from datetime import date, timedelta

import pytest

from apps.accounts.models import AccessRole, Membership
from apps.core.exceptions import DomainError
from apps.core.models import OutboxEvent
from apps.core.relay import relay_pending
from apps.notifications.models import Notification
from apps.workflows import permissions as wp
from apps.workflows import selectors, services
from apps.workflows.models import WorkflowDelegation, WorkflowTask

BASE = "/api/v1/workflows"
TODAY = date.today()


def give(wf, delegator, delegate, start=TODAY, end=TODAY + timedelta(days=7)):
    with wf.T():
        return services.create_delegation(actor=delegator, delegate_email=delegate.email, valid_from=start, valid_to=end)


def tasks_of(wf, user):
    r = wf.client(user).get(f"{BASE}/tasks/")
    assert r.status_code == 200
    return r.data["results"]


@pytest.fixture
def dl(wf, make_user, grant):
    wf.delegate = make_user()
    grant(wf.delegate, wf.company, [wp.TASK_ACT])
    return wf


def test_delegate_sees_and_decides_the_delegators_task_and_both_are_notified(dl):
    wf = dl
    give(wf, wf.boss, wf.delegate)
    wf.define([wf.by_user(wf.boss)])
    inst = wf.start()  # la tâche est créée PENDANT la délégation : le délégué est prévenu aussi
    t = tasks_of(wf, wf.delegate)
    assert len(t) == 1 and str(t[0]["delegated_from"]) == str(wf.boss.public_id) and t[0]["escalated"] is False
    assert tasks_of(wf, wf.boss)[0]["delegated_from"] is None  # le délégant la voit toujours, comme sa propre tâche
    r = wf.client(wf.delegate).post(f"{BASE}/tasks/{t[0]['id']}/approve/", {"comment": "ok"}, format="json")
    assert r.status_code == 200 and r.data["status"] == "approved"
    with wf.T():
        task = WorkflowTask.objects.get(instance=inst)
        assert task.decided_by_id == wf.delegate.id and task.on_behalf_of_id == wf.boss.id
    relay_pending()
    assert Notification.unscoped.filter(user=wf.delegate, kind="workflow_task.assigned").exists()
    assert Notification.unscoped.filter(user=wf.boss, kind="workflow_task.approved").exists()  # le délégant est informé
    done = wf.client(wf.boss).get(f"{BASE}/tasks/?status=approved").data["results"][0]
    assert str(done["on_behalf_of"]) == str(wf.boss.public_id)


def test_period_and_revocation_bound_the_delegation(dl):
    wf = dl
    wf.define([wf.by_user(wf.boss)])
    wf.start()
    future = give(wf, wf.boss, wf.delegate, TODAY + timedelta(days=2), TODAY + timedelta(days=5))
    assert tasks_of(wf, wf.delegate) == []  # pas encore commencée
    WorkflowDelegation.unscoped.filter(pk=future.pk).update(valid_from=TODAY - timedelta(days=5), valid_to=TODAY - timedelta(days=1))
    assert tasks_of(wf, wf.delegate) == []  # terminée
    WorkflowDelegation.unscoped.filter(pk=future.pk).update(valid_from=TODAY, valid_to=TODAY + timedelta(days=1))
    assert len(tasks_of(wf, wf.delegate)) == 1
    assert wf.client(wf.boss).post(f"{BASE}/delegations/{future.public_id}/revoke/").status_code == 200
    assert tasks_of(wf, wf.delegate) == []  # révoquée
    tid = tasks_of(wf, wf.boss)[0]["id"]
    assert wf.client(wf.delegate).post(f"{BASE}/tasks/{tid}/approve/").status_code == 404


def test_a_delegation_is_one_level_only_and_never_chains(dl, make_user, grant):
    wf = dl
    third = make_user()
    grant(third, wf.company, [wp.TASK_ACT])
    give(wf, wf.boss, wf.delegate)
    with pytest.raises(DomainError) as e:  # le délégué ne délègue pas ce qu'il reçoit
        give(wf, wf.delegate, third)
    assert e.value.detail.code == "workflows.delegation_chain"
    with pytest.raises(DomainError):  # on ne délègue pas à quelqu'un qui délègue lui-même
        give(wf, third, wf.boss)
    with pytest.raises(DomainError):  # un seul chevauchement par délégant
        give(wf, wf.boss, third)
    # le délégué voit les tâches du délégant, PAS celles que le délégant a lui-même reçues d'un autre
    wf.define([wf.by_user(wf.delegate)])
    wf.start(target_id=9)
    assert [t["delegated_from"] for t in tasks_of(wf, wf.delegate)] == [None]
    assert tasks_of(wf, wf.boss) == []


def test_delegate_must_be_another_active_member_with_a_uniform_error(dl, make_user, make_company, grant):
    wf = dl
    outsider, nobody = make_user(), make_user()
    other = make_company()
    grant(outsider, other, [wp.TASK_ACT])
    codes = set()
    for email in (wf.boss.email, outsider.email, nobody.email, "inconnu@example.test"):
        with wf.T():
            with pytest.raises(DomainError) as e:
                services.create_delegation(actor=wf.boss, delegate_email=email, valid_from=TODAY, valid_to=TODAY)
        codes.add((e.value.detail.code if hasattr(e.value.detail, "code") else str(e.value.detail), str(e.value.detail)))
    assert len(codes) == 1  # soi-même, étranger, sans compte : même réponse
    with wf.T():
        Membership.unscoped.filter(user=wf.delegate).update(status="suspended")
        with pytest.raises(DomainError):
            services.create_delegation(actor=wf.boss, delegate_email=wf.delegate.email, valid_from=TODAY, valid_to=TODAY)
    with wf.T(), pytest.raises(DomainError):  # période passée ou inversée
        services.create_delegation(actor=wf.boss, delegate_email=wf.boss2.email, valid_from=TODAY, valid_to=TODAY - timedelta(days=1))


def test_the_requester_cannot_approve_his_own_request_through_a_delegation(dl):
    wf = dl
    give(wf, wf.boss, wf.requester)  # le demandeur devient délégué de l'approbateur
    wf.define([wf.by_user(wf.boss)])
    inst = wf.start()
    assert tasks_of(wf, wf.requester) == []
    with wf.T():
        with pytest.raises(DomainError):
            services.decide(WorkflowTask.objects.get(instance=inst), actor=wf.requester, approve=True)


def test_a_delegator_who_is_the_requester_is_not_covered_by_the_delegate(dl):
    wf = dl
    with wf.T():
        role = AccessRole.objects.create(company=wf.company, name="valideurs")
        for u in (wf.requester, wf.boss2):
            Membership.objects.create(company=wf.company, user=u, role=role, status="active")
    give(wf, wf.requester, wf.delegate)  # le demandeur (membre du rôle) délègue
    wf.define([{"approver_kind": "role", "approver_role": role.id}])
    inst = wf.start()
    assert tasks_of(wf, wf.delegate) == []  # sa propre demande : pas de décision par son délégué
    with wf.T():
        with pytest.raises(DomainError):
            services.decide(WorkflowTask.objects.get(instance=inst), actor=wf.delegate, approve=True)
        services.decide(WorkflowTask.objects.get(instance=inst), actor=wf.boss2, approve=True)  # un autre membre peut décider


def test_role_tasks_of_the_delegator_are_covered(dl):
    wf = dl
    with wf.T():
        role = AccessRole.objects.create(company=wf.company, name="valideurs")
        Membership.objects.create(company=wf.company, user=wf.boss, role=role, status="active")
    give(wf, wf.boss, wf.delegate)
    wf.define([{"approver_kind": "role", "approver_role": role.id}])
    inst = wf.start()
    (t,) = tasks_of(wf, wf.delegate)
    assert str(t["delegated_from"]) == str(wf.boss.public_id)
    with wf.T():
        services.decide(WorkflowTask.objects.get(instance=inst), actor=wf.delegate, approve=True)
        assert WorkflowTask.objects.get(instance=inst).on_behalf_of_id == wf.boss.id


def test_delegation_api_is_personal(dl):
    wf = dl
    body = {"delegate_email": wf.delegate.email, "valid_from": str(TODAY), "valid_to": str(TODAY + timedelta(days=3))}
    r = wf.client(wf.boss).post(f"{BASE}/delegations/", {**body, "delegator": str(wf.boss2.public_id)}, format="json")  # champ ignoré
    assert r.status_code == 201 and str(r.data["delegator"]) == str(wf.boss.public_id) and r.data["direction"] == "given" and r.data["active"]
    assert r.data["delegate_email"] == wf.delegate.email
    assert wf.client(wf.boss).post(f"{BASE}/delegations/", {"valid_from": str(TODAY), "valid_to": str(TODAY)}, format="json").status_code == 400
    assert wf.client(wf.boss).post(f"{BASE}/delegations/", {**body, "delegate": str(wf.delegate.public_id)}, format="json").status_code == 400
    got = wf.client(wf.delegate).get(f"{BASE}/delegations/").data["results"]
    assert [d["direction"] for d in got] == ["received"]
    assert wf.client(wf.boss2).get(f"{BASE}/delegations/").data["results"] == []  # personne d'autre ne les voit
    did = r.data["id"]
    assert wf.client(wf.delegate).post(f"{BASE}/delegations/{did}/revoke/").status_code == 404  # le délégué ne révoque pas
    assert wf.client(wf.boss2).post(f"{BASE}/delegations/{did}/revoke/").status_code == 404
    assert wf.client(wf.boss).post(f"{BASE}/delegations/{did}/revoke/").data["active"] is False
    assert wf.client(wf.boss).post(f"{BASE}/delegations/{did}/revoke/").status_code == 400  # déjà révoquée
    ok = wf.client(wf.boss).post(f"{BASE}/delegations/", {**body, "delegate": str(wf.delegate.public_id), "delegate_email": None}, format="json")
    assert ok.status_code == 400  # les deux modes à la fois (ou email nul) : refusé


def test_delegation_api_needs_the_task_permission_and_is_tenant_isolated(dl, make_user, make_company, grant):
    wf = dl
    nobody = make_user()
    grant(nobody, wf.company, [])
    assert wf.client(nobody).get(f"{BASE}/delegations/").status_code == 403
    give(wf, wf.boss, wf.delegate)
    other = make_company()
    grant(wf.boss, other, [wp.TASK_ACT])


    r = wf.client(wf.boss).get(f"{BASE}/delegations/")
    assert len(r.data["results"]) == 1
    with services.tenant_context(other.id):
        assert selectors.my_delegations(wf.boss).count() == 0  # une délégation ne franchit pas l'entreprise


def test_delegation_events_are_audited_without_secrets_and_notify_the_delegate(dl):
    wf = dl
    d = give(wf, wf.boss, wf.delegate)
    with wf.T():
        services.revoke_delegation(d, actor=wf.boss)
    relay_pending()
    evs = {e.event_type: e for e in OutboxEvent.objects.filter(event_type__startswith="workflow_delegation.")}
    assert set(evs) == {"workflow_delegation.created", "workflow_delegation.revoked"}
    for e in evs.values():
        assert set(e.payload["changes"]) == {"valid_from", "valid_to", "delegator", "delegate", "notify"}
        assert e.payload["changes"]["notify"] == [wf.delegate.id]
    kinds = list(Notification.unscoped.filter(user=wf.delegate).order_by("id").values_list("kind", flat=True))
    assert kinds == ["workflow_delegation.created", "workflow_delegation.revoked"]
    assert Notification.unscoped.get(user=wf.delegate, kind="workflow_delegation.created").params == {
        "valid_from": str(d.valid_from), "valid_to": str(d.valid_to)}


def test_escalated_task_goes_to_the_new_assignees_delegate_not_the_old_ones(dl, make_user, grant):
    wf = dl
    director = make_user()
    grant(director, wf.company, [wp.TASK_ACT])
    wf.set_manager(wf.boss, director)
    give(wf, director, wf.delegate)
    wf.define([{**wf.by_user(wf.boss), "escalate_after_hours": 5}])
    inst = wf.start()
    from datetime import timedelta as td

    from django.utils import timezone
    with wf.T():
        services.process_overdue(now=timezone.now() + td(hours=6))
    t = wf.client(wf.delegate).get(f"{BASE}/tasks/").data["results"]
    assert len(t) == 1 and t[0]["escalated"] is True and str(t[0]["delegated_from"]) == str(director.public_id)

