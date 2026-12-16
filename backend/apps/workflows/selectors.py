from datetime import date

from django.db.models import Q

from apps.accounts.models import Membership

from .models import WorkflowDefinition, WorkflowDelegation, WorkflowInstance, WorkflowTask


def definitions():
    return WorkflowDefinition.objects.order_by("code", "-version")


def get_definition(public_id) -> WorkflowDefinition:
    return WorkflowDefinition.objects.prefetch_related("steps").get(public_id=public_id)


def _roles_of(user_ids) -> dict[int, set[int]]:
    out: dict[int, set[int]] = {u: set() for u in user_ids}
    for user_id, role_id in Membership.objects.filter(user_id__in=list(user_ids), status="active").values_list("user_id", "role_id"):
        out[user_id].add(role_id)
    return out


# ------------------------------------------------------------------------------------------ Délégations

def _active(qs, on: date):
    return qs.filter(revoked_at__isnull=True, valid_from__lte=on, valid_to__gte=on)


def active_delegations(*, delegate=None, delegator=None, on: date | None = None):
    qs = WorkflowDelegation.objects.select_related("delegator", "delegate")
    if delegate is not None:
        qs = qs.filter(delegate=delegate)
    if delegator is not None:
        qs = qs.filter(delegator=delegator)
    return _active(qs, on or date.today())


def my_delegations(user):
    """Celles que j'ai données et celles que j'ai reçues, les plus récentes d'abord."""
    return WorkflowDelegation.objects.select_related("delegator", "delegate").filter(
        Q(delegator=user) | Q(delegate=user)).order_by("-valid_from", "-id")


def get_given_delegation(user, public_id) -> WorkflowDelegation:
    return WorkflowDelegation.objects.select_related("delegator", "delegate").get(public_id=public_id, delegator=user)


def overlapping_delegations(user_ids, valid_from: date, valid_to: date):
    """Délégations non révoquées qui touchent ces utilisateurs (comme délégant ou délégué) sur la période."""
    return WorkflowDelegation.objects.filter(revoked_at__isnull=True, valid_from__lte=valid_to, valid_to__gte=valid_from).filter(
        Q(delegator_id__in=user_ids) | Q(delegate_id__in=user_ids))


class Reach:
    """Ce qu'un utilisateur peut traiter : ses tâches (nommées ou par rôle) et celles de ses délégants du jour, UN SEUL niveau
    (les tâches qu'un délégant a lui-même reçues par délégation ne se re-délèguent pas). Une tâche de sa propre demande
    ou de celle du délégant n'est jamais traitable par délégation."""

    def __init__(self, user, on: date | None = None):
        self.user = user
        self.roles = _roles_of([user.id])[user.id]
        self.delegators = {d.delegator_id: d for d in active_delegations(delegate=user, on=on)}
        self.delegator_roles = _roles_of(list(self.delegators)) if self.delegators else {}

    def query(self) -> Q:
        q = Q(assignee_user=self.user) | Q(assignee_role_id__in=self.roles)
        for delegator_id in self.delegators:
            held = Q(assignee_user_id=delegator_id) | Q(assignee_role_id__in=self.delegator_roles[delegator_id])
            q |= held & ~Q(instance__requester_id=delegator_id) & ~Q(instance__requester=self.user)
        return q

    def direct(self, task) -> bool:
        return task.assignee_user_id == self.user.id or (task.assignee_user_id is None and task.assignee_role_id in self.roles)

    def delegator_for(self, task):
        """Le délégant dont la tâche est traitée par délégation, ou None (tâche directe, ou non traitable)."""
        if self.direct(task) or task.instance.requester_id == self.user.id:
            return None
        for delegator_id, delegation in self.delegators.items():
            held = task.assignee_user_id == delegator_id or (task.assignee_user_id is None and task.assignee_role_id in self.delegator_roles[delegator_id])
            if held and task.instance.requester_id != delegator_id:
                return delegation.delegator
        return None


# ------------------------------------------------------------------------------------------ Tâches et demandes

def my_tasks(user, status="pending", reach: Reach | None = None):
    """Tâches que `user` peut voir : les siennes et celles de ses délégants (période en cours)."""
    reach = reach or Reach(user)
    qs = WorkflowTask.objects.select_related("instance__definition", "step", "on_behalf_of").filter(reach.query())
    return (qs.filter(status=status) if status else qs).order_by("-created_at")


def get_my_task(user, public_id) -> WorkflowTask:
    return my_tasks(user, status=None).get(public_id=public_id)


def instances(user, *, all_access: bool):
    qs = WorkflowInstance.objects.select_related("definition", "requester")
    if not all_access:
        qs = qs.filter(Q(requester=user) | Q(tasks__in=my_tasks(user, status=None))).distinct()
    return qs.order_by("-created_at")


def delegate_ids_of(delegator_ids, on: date | None = None) -> set[int]:
    """Délégués du jour de ces délégants."""
    ids = list(delegator_ids)
    if not ids:
        return set()
    return set(_active(WorkflowDelegation.objects.filter(delegator_id__in=ids), on or date.today()).values_list("delegate_id", flat=True))
