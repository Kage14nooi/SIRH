from datetime import timedelta

import pytest
from django.utils import timezone

from apps.accounts.models import AccessRole, Membership
from apps.core.exceptions import DomainError
from apps.core.models import OutboxEvent
from apps.core.relay import relay_pending
from apps.notifications.models import Notification
from apps.workflows import services, tasks
from apps.workflows.models import WorkflowTask


def step(wf, user, **timing):
    return {**wf.by_user(user), **timing}


def reload(wf, task):
    with wf.T():
        return WorkflowTask.objects.select_related("instance").get(pk=task.pk)


def later(hours):
    return timezone.now() + timedelta(hours=hours)


def run(wf, hours):
    with wf.T():
        return services.process_overdue(now=later(hours))


def events_of(kind):
    return list(OutboxEvent.objects.filter(event_type=kind).order_by("id"))


# ------------------------------------------------------------------------------------------ Rappels

def test_reminder_is_sent_once_after_the_delay_to_the_assignee(wf):
    wf.define([step(wf, wf.boss, remind_after_hours=24, escalate_after_hours=72)])
    task = wf.task_of(wf.start(), wf.boss)
    assert run(wf, 23)["reminded"] == 0 and events_of("workflow_task.reminder") == []
    assert run(wf, 25)["reminded"] == 1
    assert run(wf, 40)["reminded"] == 0  # un seul rappel
    (ev,) = events_of("workflow_task.reminder")
    assert ev.payload["changes"]["notify"] == [wf.boss.id] and reload(wf, task).reminded_at is not None


def test_reminder_to_a_role_goes_to_its_members_without_the_requester(wf, make_user, grant):
    with wf.T():
        role = AccessRole.objects.create(company=wf.company, name="valideurs")
        for u in (wf.boss, wf.boss2, wf.requester):
            Membership.objects.create(company=wf.company, user=u, role=role, status="active")
    wf.define([{"approver_kind": "role", "approver_role": role.id, "remind_after_hours": 1}])
    wf.start()
    # les membres du rôle sont notifiés à l'ouverture, puis rappelés ; jamais le demandeur
    run(wf, 2)
    (ev,) = events_of("workflow_task.reminder")
    assert sorted(ev.payload["changes"]["notify"]) == sorted([wf.boss.id, wf.boss2.id])


# ------------------------------------------------------------------------------------------ Escalade

def test_escalation_goes_to_the_manager_once_and_keeps_the_history(wf, make_user, grant):
    director = make_user()
    grant(director, wf.company, [])
    wf.set_manager(wf.boss, director)
    wf.define([step(wf, wf.boss, escalate_after_hours=48)])
    inst = wf.start()
    task = wf.task_of(inst, wf.boss)
    assert run(wf, 47)["escalated"] == 0
    assert run(wf, 49)["escalated"] == 1
    assert run(wf, 200)["escalated"] == 0  # une seule fois
    t = reload(wf, task)
    assert t.assignee_user_id == director.id and t.escalated_from_user_id == wf.boss.id and t.escalated_at is not None
    assert t.status == "pending" and t.instance.status == "in_progress"  # état de la tâche, pas de l'instance
    (ev,) = events_of("workflow_task.escalated")
    assert sorted(ev.payload["changes"]["notify"]) == sorted([director.id, wf.boss.id])
    with pytest.raises(DomainError):  # l'ancien approbateur n'a plus la main
        with wf.T():
            services.decide(t, actor=wf.boss, approve=True)
    with wf.T():
        services.decide(t, actor=director, approve=True)
    inst.refresh_from_db()
    assert inst.status == "approved"


def test_escalation_falls_back_to_the_role_when_no_manager(wf, make_user):
    backup = make_user()
    with wf.T():
        role = AccessRole.objects.create(company=wf.company, name="repli")
        Membership.objects.create(company=wf.company, user=backup, role=role, status="active")
    wf.define([step(wf, wf.boss, escalate_after_hours=10, escalate_role=role.id)])
    task = wf.task_of(wf.start(), wf.boss)
    assert run(wf, 11)["escalated"] == 1
    t = reload(wf, task)
    assert t.assignee_user_id is None and t.assignee_role_id == role.id and t.escalated_from_user_id == wf.boss.id
    with wf.T():
        services.decide(t, actor=backup, approve=True)


def test_no_manager_and_no_fallback_means_no_invention_and_a_single_failure_event(wf):
    wf.define([step(wf, wf.boss, escalate_after_hours=10)])
    task = wf.task_of(wf.start(), wf.boss)
    assert run(wf, 11)["escalation_failed"] == 1
    assert run(wf, 30)["escalation_failed"] == 0 and len(events_of("workflow_task.escalation_failed")) == 1
    t = reload(wf, task)
    assert t.assignee_user_id == wf.boss.id and t.escalated_at is None and t.escalation_failed_at is not None


def test_never_escalates_to_the_requester(wf):
    wf.set_manager(wf.boss, wf.requester)  # le responsable de l'approbateur est... le demandeur
    wf.define([step(wf, wf.boss, escalate_after_hours=10)])
    task = wf.task_of(wf.start(), wf.boss)
    assert run(wf, 11)["escalation_failed"] == 1
    assert reload(wf, task).assignee_user_id == wf.boss.id


def test_role_task_without_fallback_is_not_moved(wf):
    with wf.T():
        role = AccessRole.objects.create(company=wf.company, name="valideurs")
        Membership.objects.create(company=wf.company, user=wf.boss, role=role, status="active")
    wf.define([{"approver_kind": "role", "approver_role": role.id, "escalate_after_hours": 5}])
    task = wf.task_of(wf.start(), wf.boss)
    assert run(wf, 6)["escalation_failed"] == 1 and reload(wf, task).assignee_role_id == role.id


def test_closed_requests_are_ignored_and_runs_are_idempotent(wf):
    wf.define([step(wf, wf.boss, remind_after_hours=1, escalate_after_hours=2)])
    inst = wf.start()
    with wf.T():
        services.cancel(inst, actor=wf.requester)
    assert run(wf, 100) == {"reminded": 0, "escalated": 0, "escalation_failed": 0}


def test_timing_validation(wf):
    for bad in ({"remind_after_hours": 10, "escalate_after_hours": 10}, {"remind_after_hours": 0}, {"remind_after_hours": True},
                {"escalate_after_hours": 24 * 91}, {"escalate_role": 999999, "escalate_after_hours": 5}):
        with pytest.raises(DomainError):
            wf.define([step(wf, wf.boss, **bad)])
    with pytest.raises(DomainError):  # repli sans délai d'escalade
        with wf.T():
            role = AccessRole.objects.create(company=wf.company, name="r")
        wf.define([step(wf, wf.boss, escalate_role=role.id)])
    d = wf.define([step(wf, wf.boss, remind_after_hours=1, escalate_after_hours=2)])
    with wf.T():
        s = d.steps.get()
    assert (s.remind_after_hours, s.escalate_after_hours) == (1, 2)


def test_each_company_is_processed_in_its_own_tenant(wf, make_company, make_user, grant, api):
    wf.define([step(wf, wf.boss, remind_after_hours=1)])
    wf.start()
    other = make_company()
    admin, approver, req2 = make_user(), make_user(), make_user()
    grant(approver, other, [])
    with services.tenant_context(other.id):
        services.create_definition(actor=admin, code="test.request", label="B", steps=[wf.by_user(approver) | {"remind_after_hours": 1}])
        services.start(code="test.request", target_type="thing", target_id=1, requester=req2)
    stats = services.process_overdue(now=later(5))
    assert stats["reminded"] == 2
    companies = sorted(e.company_id for e in events_of("workflow_task.reminder"))
    assert companies == sorted([wf.company.id, other.id])


def test_outbox_carries_no_sensitive_values_and_whitelisted_notification_params(wf):
    wf.define([step(wf, wf.boss, remind_after_hours=1)])
    wf.start(context={"days": "3"})
    run(wf, 2)
    (ev,) = events_of("workflow_task.reminder")
    assert set(ev.payload["changes"]) == {"code", "target_type", "target_id", "step", "notify"}
    relay_pending()
    n = Notification.unscoped.get(user=wf.boss, kind="workflow_task.reminder")
    assert set(n.params) <= {"code", "target_type", "target_id", "step", "version", "valid_from", "valid_to"}


def test_celery_entry_point_and_schedule(wf):
    from django.conf import settings
    assert tasks.process_overdue_tasks() == {"reminded": 0, "escalated": 0, "escalation_failed": 0}
    entry = settings.CELERY_BEAT_SCHEDULE["workflows-process-overdue"]
    assert entry["task"] == "apps.workflows.tasks.process_overdue_tasks"
    assert settings.CELERY_TASK_ROUTES["apps.workflows.tasks.*"] == {"queue": "default"}
