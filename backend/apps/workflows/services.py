"""Moteur de workflows. Règles : version figée au lancement, étapes conditionnelles déclaratives, approbateur résolu à la
création de la tâche (utilisateur, rôle, responsable N+1), jamais le demandeur lui-même, effets de fin par gestionnaire
enregistré (dans la même transaction), chaque transition dans l'outbox donc dans l'audit."""
import logging
from datetime import date
from decimal import Decimal, InvalidOperation

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from apps.accounts.models import AccessRole, Membership, User
from apps.core import events
from apps.core.exceptions import DomainError
from apps.core.tenant_context import require_tenant_id, tenant_context
from apps.employees import selectors as emp

from . import registry, selectors
from .models import OPERATORS, WorkflowDefinition, WorkflowDelegation, WorkflowInstance, WorkflowStep, WorkflowTask

logger = logging.getLogger(__name__)

_OPS = {
    "gt": lambda a, b: a > b, "gte": lambda a, b: a >= b, "lt": lambda a, b: a < b,
    "lte": lambda a, b: a <= b, "eq": lambda a, b: a == b, "ne": lambda a, b: a != b,
}


def _err(message, code):
    raise DomainError(message, code=f"workflows.{code}")


# ------------------------------------------------------------------------------------------ Définitions

def _validate_condition(cond):
    if cond is None:
        return
    if not isinstance(cond, dict) or set(cond) != {"field", "op", "value"} or cond["op"] not in OPERATORS \
            or not isinstance(cond["field"], str) or isinstance(cond["value"], bool) or not isinstance(cond["value"], (int, float, str)):
        _err("Condition invalide : {field, op, value} avec op parmi " + ", ".join(OPERATORS) + ".", "condition_invalid")


MAX_HOURS = 24 * 90  # 90 jours : borne de sûreté, pas une règle légale


def _timing(position: int, s: dict) -> dict:
    """Rappel, escalade et rôle de repli d'une étape : entiers d'heures positifs, rappel avant escalade, repli cohérent."""
    out = {}
    for key in ("remind_after_hours", "escalate_after_hours"):
        v = s.get(key)
        if v is not None and (isinstance(v, bool) or not isinstance(v, int) or not 1 <= v <= MAX_HOURS):
            _err(f"Étape {position} : {key} doit être un nombre d'heures entre 1 et {MAX_HOURS}.", "timing_invalid")
        out[key] = v
    if out["remind_after_hours"] and out["escalate_after_hours"] and out["remind_after_hours"] >= out["escalate_after_hours"]:
        _err(f"Étape {position} : le rappel doit précéder l'escalade.", "timing_invalid")
    role = None
    if s.get("escalate_role") is not None:
        role = AccessRole.objects.filter(id=s["escalate_role"]).first()
        if role is None:
            _err(f"Étape {position} : rôle de repli d'escalade inconnu.", "approver_invalid")
        if not out["escalate_after_hours"]:
            _err(f"Étape {position} : un rôle de repli exige un délai d'escalade.", "timing_invalid")
    out["escalate_role"] = role
    return out


@transaction.atomic
def create_definition(*, actor, code: str, label: str, steps: list[dict]) -> WorkflowDefinition:
    """Crée la version suivante de `code` et la rend active (les demandes en cours gardent l'ancienne version)."""
    company_id = require_tenant_id()
    if not steps:
        _err("Une définition exige au moins une étape.", "steps_required")
    if not registry.is_registered(code):
        _err("Aucun module n'a enregistré ce type de demande.", "unknown_code")
    resolved = []
    for i, s in enumerate(steps, start=1):
        kind = s.get("approver_kind")
        user = role = None
        if kind == "user":
            user = User.objects.filter(public_id=s.get("approver_user"), memberships__company_id=company_id, memberships__status="active").first() \
                if s.get("approver_user") else None
            if user is None:
                _err(f"Étape {i} : utilisateur approbateur inconnu dans cette entreprise.", "approver_invalid")
        elif kind == "role":
            role = AccessRole.objects.filter(id=s.get("approver_role")).first()
            if role is None:
                _err(f"Étape {i} : rôle approbateur inconnu.", "approver_invalid")
        elif kind != "manager":
            _err(f"Étape {i} : type d'approbateur invalide.", "approver_invalid")
        _validate_condition(s.get("condition"))
        resolved.append((i, s, kind, user, role, _timing(i, s)))
    last = WorkflowDefinition.objects.filter(code=code).order_by("-version").first()
    WorkflowDefinition.objects.filter(code=code, is_active=True).update(is_active=False)
    definition = WorkflowDefinition.objects.create(code=code, label=label, version=(last.version + 1) if last else 1, created_by=actor)
    for i, s, kind, user, role, timing in resolved:
        WorkflowStep.objects.create(definition=definition, position=i, label=s.get("label") or f"Étape {i}", approver_kind=kind,
                                    approver_user=user, approver_role=role, condition=s.get("condition"), **timing)
    events.publish("workflow_definition.created", aggregate_type="workflow_definition", aggregate_id=definition.id,
                   changes={"code": code, "version": definition.version, "steps": len(resolved)})
    return definition


# ------------------------------------------------------------------------------------------ Moteur

def _condition_holds(cond, context) -> bool:
    if not cond:
        return True
    value = context.get(cond["field"])
    if value is None:
        return False  # valeur absente : on ne présume pas, l'étape (plus prudente) est appliquée seulement si la condition est vraie
    try:
        left, right = value, cond["value"]
        if not isinstance(left, str) or not isinstance(right, str):  # nombres : comparaison exacte en Decimal (jamais float)
            left, right = Decimal(str(left)), Decimal(str(right))
        return _OPS[cond["op"]](left, right)
    except (TypeError, InvalidOperation):
        return False


def _next_step(instance, after: int):
    for step in instance.definition.steps.filter(position__gt=after).order_by("position"):
        if _condition_holds(step.condition, instance.context):
            return step
    return None


def _manager_user(user):
    """Compte du responsable (N+1) actuel de `user`, ou None."""
    me = emp.own_employee(user)
    assignment = emp.current_assignment(me.id) if me else None
    manager = assignment.manager if assignment else None
    return manager.user if manager else None


def _role_recipients(role, requester_id) -> list[int]:
    return list(Membership.objects.filter(role=role, status="active").exclude(user_id=requester_id)
                .values_list("user_id", flat=True).distinct())


def _task_changes(task, instance, **extra) -> dict:
    """Seules des valeurs non sensibles ; `notify` désigne les destinataires (voir apps.notifications)."""
    return {"code": instance.definition.code, "target_type": instance.target_type, "target_id": instance.target_id,
            "step": task.step.position, **extra}


def _open_task(instance, step) -> WorkflowTask:
    user = role = None
    if step.approver_kind == "user":
        user = step.approver_user
    elif step.approver_kind == "role":
        role = step.approver_role
    else:  # manager : N+1 de l'employé demandeur
        user = _manager_user(instance.requester)
        if user is None:
            _err("Le demandeur n'a pas de responsable rattaché à un compte : impossible de router la demande.", "no_approver")
    if user is not None and user.id == instance.requester_id:
        _err("Le demandeur ne peut pas approuver sa propre demande.", "self_approval")
    task = WorkflowTask.objects.create(instance=instance, step=step, assignee_user=user, assignee_role=role)
    recipients = [user.id] if user is not None else _role_recipients(role, instance.requester_id)
    # Les délégués du jour sont prévenus aussi : ils peuvent traiter la tâche à la place du délégant.
    delegates = selectors.delegate_ids_of(recipients) - {instance.requester_id}
    events.publish("workflow_task.assigned", aggregate_type="workflow_task", aggregate_id=task.id,
                   changes=_task_changes(task, instance, notify=sorted(set(recipients) | delegates)))
    return task


def _finish(instance, status):
    instance.status = status
    instance.current_position = None
    instance.completed_at = timezone.now()
    instance.save(update_fields=["status", "current_position", "completed_at"])
    handler = registry.get(instance.definition.code)
    if handler:
        {"approved": handler.on_approved, "rejected": handler.on_rejected, "cancelled": handler.on_cancelled}[status](instance)
    events.publish(f"workflow.{status}", aggregate_type="workflow_instance", aggregate_id=instance.id,
                   changes={"code": instance.definition.code, "target_type": instance.target_type, "target_id": instance.target_id,
                            # le demandeur est informé de l'issue, sauf s'il l'a lui-même provoquée (annulation)
                            "notify": [] if status == "cancelled" else [instance.requester_id]})


def _advance(instance, after: int):
    step = _next_step(instance, after)
    if step is None:
        _finish(instance, "approved")
        return
    instance.current_position = step.position
    instance.save(update_fields=["current_position"])
    _open_task(instance, step)


@transaction.atomic
def start(*, code: str, target_type: str, target_id: int, requester, context: dict | None = None) -> WorkflowInstance:
    """Lance une demande avec la version ACTIVE de `code`. Appelé par le module métier (dans sa transaction)."""
    require_tenant_id()
    definition = WorkflowDefinition.objects.filter(code=code, is_active=True).first()
    if definition is None:
        _err("Aucun workflow actif pour ce type de demande.", "no_definition")
    try:
        with transaction.atomic():
            instance = WorkflowInstance.objects.create(definition=definition, target_type=target_type, target_id=target_id,
                                                       requester=requester, context=context or {})
    except IntegrityError:
        _err("Une demande est déjà en cours pour cet objet.", "already_open")
    events.publish("workflow.started", aggregate_type="workflow_instance", aggregate_id=instance.id,
                   changes={"code": code, "version": definition.version, "target_type": target_type, "target_id": target_id})
    _advance(instance, 0)
    return instance


@transaction.atomic
def decide(task: WorkflowTask, *, actor, approve: bool, comment: str = "") -> WorkflowInstance:
    task = WorkflowTask.objects.select_for_update().select_related("instance__definition", "step").get(pk=task.pk)
    instance = task.instance
    if task.status != "pending" or instance.status != "in_progress":
        _err("Cette tâche n'est plus à traiter.", "task_closed")
    reach = selectors.Reach(actor)
    delegator = None
    if not reach.direct(task):
        delegator = reach.delegator_for(task)  # délégation du jour, un seul niveau, jamais pour sa propre demande
        if delegator is None:
            _err("Cette tâche ne vous est pas assignée.", "not_assignee")
    if actor.id == instance.requester_id:
        _err("Le demandeur ne peut pas décider sa propre demande.", "self_approval")
    task.status = "approved" if approve else "rejected"
    task.decided_by, task.decided_at, task.comment, task.on_behalf_of = actor, timezone.now(), comment[:500], delegator
    task.save(update_fields=["status", "decided_by", "decided_at", "comment", "on_behalf_of"])
    # Le délégant est informé qu'on a décidé à sa place.
    events.publish(f"workflow_task.{task.status}", aggregate_type="workflow_task", aggregate_id=task.id,
                   changes=_task_changes(task, instance, instance_id=instance.id,
                                         **({"on_behalf_of": delegator.id, "notify": [delegator.id]} if delegator else {})))
    if approve:
        _advance(instance, task.step.position)
    else:
        _finish(instance, "rejected")
    return instance


@transaction.atomic
def cancel(instance: WorkflowInstance, *, actor) -> WorkflowInstance:
    instance = WorkflowInstance.objects.select_for_update().select_related("definition").get(pk=instance.pk)
    if instance.status != "in_progress":
        _err("Cette demande est déjà clôturée.", "instance_closed")
    if instance.requester_id != actor.id:
        _err("Seul le demandeur peut annuler sa demande.", "not_requester")
    instance.tasks.filter(status="pending").update(status="cancelled")
    _finish(instance, "cancelled")
    return instance


# ------------------------------------------------------------------------------------------ Délégation

@transaction.atomic
def create_delegation(*, actor, valid_from, valid_to, delegate_email: str | None = None, delegate_public_id=None) -> WorkflowDelegation:
    """Délégation PERSONNELLE : `actor` confie ses tâches à un autre membre actif pour la période (dates incluses).
    Un seul niveau : ni chaîne, ni chevauchement avec une autre délégation du même délégant. Le délégué inconnu, inactif ou
    étranger à l'entreprise reçoit la même erreur (pas d'oracle sur les comptes)."""
    require_tenant_id()
    today = date.today()
    if valid_to < valid_from or valid_to < today:
        _err("Période invalide : la fin précède le début ou est déjà passée.", "dates_invalid")
    members = Membership.objects.select_related("user").filter(status="active", user__status="active")
    if delegate_public_id is not None:
        members = members.filter(user__public_id=delegate_public_id)
    elif delegate_email:
        members = members.filter(user__email__iexact=delegate_email.strip())
    else:
        members = members.none()
    membership = members.first()
    if membership is None or membership.user_id == actor.id:
        _err("Délégué invalide : il doit être un autre membre actif de l'entreprise.", "delegate_invalid")
    delegate = membership.user
    for other in selectors.overlapping_delegations([actor.id, delegate.id], valid_from, valid_to):
        if other.delegator_id == actor.id:
            _err("Vous avez déjà une délégation sur cette période : révoquez-la d'abord.", "delegation_overlap")
        if other.delegate_id == actor.id or other.delegator_id == delegate.id:
            _err("Pas de délégation en chaîne : un délégué ne délègue pas, et on ne délègue pas à quelqu'un qui délègue.", "delegation_chain")
    delegation = WorkflowDelegation.objects.create(delegator=actor, delegate=delegate, valid_from=valid_from, valid_to=valid_to, created_by=actor)
    events.publish("workflow_delegation.created", aggregate_type="workflow_delegation", aggregate_id=delegation.id,
                   changes={"valid_from": str(valid_from), "valid_to": str(valid_to), "delegator": actor.id, "delegate": delegate.id,
                            "notify": [delegate.id]})
    return delegation


@transaction.atomic
def revoke_delegation(delegation: WorkflowDelegation, *, actor) -> WorkflowDelegation:
    delegation = WorkflowDelegation.objects.select_for_update().get(pk=delegation.pk)
    if delegation.delegator_id != actor.id:
        _err("Seul le délégant peut révoquer sa délégation.", "not_delegator")
    if delegation.revoked_at is not None or delegation.valid_to < date.today():
        _err("Cette délégation est déjà terminée ou révoquée.", "delegation_closed")
    delegation.revoked_at = timezone.now()
    delegation.save(update_fields=["revoked_at"])
    events.publish("workflow_delegation.revoked", aggregate_type="workflow_delegation", aggregate_id=delegation.id,
                   changes={"valid_from": str(delegation.valid_from), "valid_to": str(delegation.valid_to),
                            "delegator": actor.id, "delegate": delegation.delegate_id, "notify": [delegation.delegate_id]})
    return delegation


# ------------------------------------------------------------------------------------------ Rappels et escalade (beat)

def _locked_open_task(task_id: int):
    """La tâche verrouillée si elle est encore ouverte (sinon None) : deux passages du beat ne la traitent pas deux fois."""
    task = (WorkflowTask.objects.select_for_update(skip_locked=True).select_related("instance__definition", "instance__requester", "step")
            .filter(pk=task_id, status="pending", instance__status="in_progress").first())
    return task


def _age_hours(task, now) -> float:
    return (now - task.created_at).total_seconds() / 3600


@transaction.atomic
def _remind(task_id: int, now) -> bool:
    task = _locked_open_task(task_id)
    hours = task.step.remind_after_hours if task else None
    if task is None or task.reminded_at is not None or not hours or _age_hours(task, now) < hours:
        return False
    task.reminded_at = now
    task.save(update_fields=["reminded_at"])
    recipients = [task.assignee_user_id] if task.assignee_user_id else _role_recipients(task.assignee_role, task.instance.requester_id)
    events.publish("workflow_task.reminder", aggregate_type="workflow_task", aggregate_id=task.id,
                   changes=_task_changes(task, task.instance, notify=recipients))
    return True


@transaction.atomic
def _escalate(task_id: int, now) -> str | None:
    """'escalated', 'failed' ou None (rien à faire). Une seule fois par tâche, jamais vers le demandeur."""
    task = _locked_open_task(task_id)
    hours = task.step.escalate_after_hours if task else None
    if task is None or task.escalated_at or task.escalation_failed_at or not hours or _age_hours(task, now) < hours:
        return None
    instance, requester_id = task.instance, task.instance.requester_id
    target_user = target_role = None
    if task.assignee_user_id:
        manager = _manager_user(task.assignee_user)
        if manager and manager.id not in (requester_id, task.assignee_user_id) and \
                Membership.objects.filter(user=manager, status="active").exists():
            target_user = manager
    if target_user is None and task.step.escalate_role_id and task.step.escalate_role_id != task.assignee_role_id \
            and _role_recipients(task.step.escalate_role, requester_id):
        target_role = task.step.escalate_role
    if target_user is None and target_role is None:
        task.escalation_failed_at = now
        task.save(update_fields=["escalation_failed_at"])
        events.publish("workflow_task.escalation_failed", aggregate_type="workflow_task", aggregate_id=task.id,
                       changes=_task_changes(task, instance, notify=[]))  # pas d'invention : la tâche reste en place
        return "failed"
    previous_user_id = task.assignee_user_id
    task.escalated_from_user_id, task.escalated_from_role_id = previous_user_id, task.assignee_role_id
    task.assignee_user, task.assignee_role, task.escalated_at = target_user, target_role, now
    task.save(update_fields=["escalated_from_user", "escalated_from_role", "assignee_user", "assignee_role", "escalated_at"])
    recipients = [target_user.id] if target_user else _role_recipients(target_role, requester_id)
    notify = set(recipients) | selectors.delegate_ids_of(recipients)
    if previous_user_id:
        notify.add(previous_user_id)  # l'ancien approbateur sait que la tâche lui a été retirée
    events.publish("workflow_task.escalated", aggregate_type="workflow_task", aggregate_id=task.id,
                   changes=_task_changes(task, instance, notify=sorted(notify - {requester_id})))
    return "escalated"


def process_overdue(*, now=None, page_size: int = 200) -> dict:
    """Passage du beat : rappels puis escalades, entreprise par entreprise, par pages. Idempotent (une tâche est rappelée
    et escaladée au plus une fois ; les tâches verrouillées par un autre passage sont ignorées)."""
    now = now or timezone.now()
    stats = {"reminded": 0, "escalated": 0, "escalation_failed": 0}
    waiting = (Q(reminded_at__isnull=True, step__remind_after_hours__isnull=False)
               | Q(escalated_at__isnull=True, escalation_failed_at__isnull=True, step__escalate_after_hours__isnull=False))
    base = WorkflowTask.unscoped.filter(status="pending", instance__status="in_progress").filter(waiting)
    for company_id in sorted(set(base.values_list("company_id", flat=True))):
        with tenant_context(company_id):
            last = 0
            while True:
                ids = list(base.filter(company_id=company_id, id__gt=last).order_by("id").values_list("id", flat=True)[:page_size])
                if not ids:
                    break
                for task_id in ids:
                    try:
                        stats["reminded"] += _remind(task_id, now)
                        outcome = _escalate(task_id, now)
                    except Exception:  # une tâche en échec ne bloque pas les autres ; elle sera reprise au prochain passage
                        logger.exception("workflow_overdue_failed task=%s", task_id)
                        continue
                    if outcome == "escalated":
                        stats["escalated"] += 1
                    elif outcome == "failed":
                        stats["escalation_failed"] += 1
                last = ids[-1]
    return stats
