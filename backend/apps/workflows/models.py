import uuid

from django.conf import settings
from django.db import models

from apps.core.models import TenantModel

OPERATORS = ("gt", "gte", "lt", "lte", "eq", "ne")


class WorkflowDefinition(TenantModel):
    """Définition versionnée par type de demande (`code`, ex. « leave.request »). Une version publiée ne se modifie pas :
    on en crée une nouvelle, les demandes en cours gardent la version de leur lancement."""

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    code = models.CharField(max_length=60)
    version = models.PositiveIntegerField()
    label = models.CharField(max_length=150)
    is_active = models.BooleanField(default=True)  # une seule version active par code
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "workflow_definition"
        constraints = [models.UniqueConstraint(fields=["company", "code", "version"], name="uq_wf_definition_version")]


class WorkflowStep(TenantModel):
    KINDS = [(k, k) for k in ("user", "role", "manager")]

    definition = models.ForeignKey(WorkflowDefinition, on_delete=models.PROTECT, related_name="steps")
    position = models.PositiveSmallIntegerField()
    label = models.CharField(max_length=150)
    approver_kind = models.CharField(max_length=10, choices=KINDS)
    approver_user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    approver_role = models.ForeignKey("accounts.AccessRole", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    # Condition déclarative : {"field": "days", "op": "gt", "value": 5}. Étape ignorée si elle est fausse. Pas de code libre.
    condition = models.JSONField(null=True, blank=True)
    # Délais (heures depuis la création de la tâche) : NULL = jamais de rappel / d'escalade pour cette étape.
    remind_after_hours = models.PositiveIntegerField(null=True, blank=True)
    escalate_after_hours = models.PositiveIntegerField(null=True, blank=True)
    # Repli de l'escalade quand l'approbateur n'a pas de responsable résolvable. Sans lui : pas d'invention, événement d'échec.
    escalate_role = models.ForeignKey("accounts.AccessRole", null=True, blank=True, on_delete=models.PROTECT, related_name="+")

    class Meta:
        db_table = "workflow_step"
        constraints = [models.UniqueConstraint(fields=["definition", "position"], name="uq_wf_step_position")]


class WorkflowInstance(TenantModel):
    STATUS = [(s, s) for s in ("in_progress", "approved", "rejected", "cancelled")]

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    definition = models.ForeignKey(WorkflowDefinition, on_delete=models.PROTECT, related_name="instances")
    target_type = models.CharField(max_length=60)
    target_id = models.BigIntegerField()
    requester = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    status = models.CharField(max_length=15, choices=STATUS, default="in_progress")
    current_position = models.PositiveSmallIntegerField(null=True)
    context = models.JSONField(default=dict)  # valeurs des conditions (jamais de donnée sensible)
    # 1 tant que la demande est en cours, NULL ensuite : MySQL n'a pas d'index unique partiel, on passe par une colonne générée.
    open_flag = models.GeneratedField(expression=models.Case(models.When(status="in_progress", then=models.Value(1)), default=None,
                                                             output_field=models.IntegerField(null=True)),
                                      output_field=models.IntegerField(null=True), db_persist=True)
    created_at = models.DateTimeField(auto_now_add=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "workflow_instance"
        indexes = [models.Index(fields=["company", "target_type", "target_id"], name="ix_wf_instance_target"),
                   models.Index(fields=["company", "status"], name="ix_wf_instance_status")]
        constraints = [
            # Une seule demande en cours par objet cible.
            models.UniqueConstraint(fields=["company", "target_type", "target_id", "open_flag"], name="uq_wf_instance_open"),
            models.CheckConstraint(condition=models.Q(status__in=["in_progress", "approved", "rejected", "cancelled"]), name="ck_wf_instance_status"),
        ]


class WorkflowTask(TenantModel):
    STATUS = [(s, s) for s in ("pending", "approved", "rejected", "cancelled")]

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    instance = models.ForeignKey(WorkflowInstance, on_delete=models.PROTECT, related_name="tasks")
    step = models.ForeignKey(WorkflowStep, on_delete=models.PROTECT, related_name="+")
    assignee_user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    assignee_role = models.ForeignKey("accounts.AccessRole", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    status = models.CharField(max_length=10, choices=STATUS, default="pending")
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    decided_at = models.DateTimeField(null=True, blank=True)
    comment = models.CharField(max_length=500, blank=True, default="")
    # Délégation : le délégué décide (`decided_by`) pour le délégant (`on_behalf_of`).
    on_behalf_of = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    # Escalade (état de la TÂCHE, l'instance reste en cours) : une seule fois, avec l'historique de l'assignation d'origine.
    escalated_at = models.DateTimeField(null=True, blank=True)
    escalated_from_user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    escalated_from_role = models.ForeignKey("accounts.AccessRole", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    escalation_failed_at = models.DateTimeField(null=True, blank=True)  # une seule alerte d'échec, pas une par passage du beat
    reminded_at = models.DateTimeField(null=True, blank=True)  # un seul rappel par tâche
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "workflow_task"
        indexes = [models.Index(fields=["company", "status", "assignee_user"], name="ix_wf_task_assignee")]
        constraints = [
            models.CheckConstraint(condition=models.Q(status__in=["pending", "approved", "rejected", "cancelled"]), name="ck_wf_task_status"),
            models.CheckConstraint(condition=models.Q(assignee_user__isnull=False) | models.Q(assignee_role__isnull=False), name="ck_wf_task_assignee"),
        ]


class WorkflowDelegation(TenantModel):
    """Le délégant confie SES tâches à un délégué pendant une période (dates incluses). Personnelle : créée par le délégant.
    Un seul niveau : le délégué ne re-délègue pas ce qu'il reçoit, et un délégué ne peut pas être lui-même délégant en même temps."""

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    delegator = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    delegate = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    valid_from = models.DateField()
    valid_to = models.DateField()
    revoked_at = models.DateTimeField(null=True, blank=True)
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "workflow_delegation"
        indexes = [models.Index(fields=["company", "delegate", "valid_from", "valid_to"], name="ix_wf_deleg_delegate"),
                   models.Index(fields=["company", "delegator", "valid_from", "valid_to"], name="ix_wf_deleg_delegator")]
        constraints = [
            models.CheckConstraint(condition=models.Q(valid_to__gte=models.F("valid_from")), name="ck_wf_deleg_dates"),
            models.CheckConstraint(condition=~models.Q(delegator=models.F("delegate")), name="ck_wf_deleg_self"),
        ]
