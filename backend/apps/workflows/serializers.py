from datetime import date

from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from . import registry
from .models import OPERATORS, WorkflowDefinition, WorkflowDelegation, WorkflowInstance, WorkflowStep, WorkflowTask


class ConditionReadSerializer(serializers.Serializer):
    """Forme d'une condition en lecture (le champ JSON du modèle serait typé « inconnu » dans le schéma)."""

    field = serializers.CharField(read_only=True)
    op = serializers.ChoiceField(choices=OPERATORS, read_only=True)
    value = serializers.JSONField(read_only=True)


class StepSerializer(serializers.ModelSerializer):
    condition = ConditionReadSerializer(read_only=True, allow_null=True)
    approver_user = serializers.UUIDField(source="approver_user.public_id", read_only=True, allow_null=True)
    approver_role = serializers.IntegerField(source="approver_role_id", read_only=True, allow_null=True)
    escalate_role = serializers.IntegerField(source="escalate_role_id", read_only=True, allow_null=True)

    class Meta:
        model = WorkflowStep
        fields = ["position", "label", "approver_kind", "approver_user", "approver_role", "condition",
                  "remind_after_hours", "escalate_after_hours", "escalate_role"]
        read_only_fields = fields


class DefinitionSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(source="public_id", read_only=True)
    steps = StepSerializer(many=True, read_only=True)

    class Meta:
        model = WorkflowDefinition
        fields = ["id", "code", "version", "label", "is_active", "created_at", "steps"]
        read_only_fields = fields


class ConditionSerializer(serializers.Serializer):
    field = serializers.CharField(max_length=60)
    op = serializers.ChoiceField(choices=OPERATORS)
    value = serializers.JSONField()


class StepWriteSerializer(serializers.Serializer):
    label = serializers.CharField(max_length=150, required=False)
    approver_kind = serializers.ChoiceField(choices=["user", "role", "manager"])
    approver_user = serializers.UUIDField(required=False)
    approver_role = serializers.IntegerField(required=False)
    condition = ConditionSerializer(required=False, allow_null=True)
    remind_after_hours = serializers.IntegerField(required=False, allow_null=True, min_value=1)
    escalate_after_hours = serializers.IntegerField(required=False, allow_null=True, min_value=1)
    escalate_role = serializers.IntegerField(required=False, allow_null=True)


class DefinitionWriteSerializer(serializers.Serializer):
    code = serializers.CharField(max_length=60)
    label = serializers.CharField(max_length=150)
    steps = StepWriteSerializer(many=True, allow_empty=False)


class InstanceSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(source="public_id", read_only=True)
    code = serializers.CharField(source="definition.code", read_only=True)
    version = serializers.IntegerField(source="definition.version", read_only=True)

    class Meta:
        model = WorkflowInstance
        fields = ["id", "code", "version", "target_type", "target_id", "status", "current_position", "created_at", "completed_at"]
        read_only_fields = fields


class TaskSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(source="public_id", read_only=True)
    instance = InstanceSerializer(read_only=True)
    step = serializers.CharField(source="step.label", read_only=True)
    escalated = serializers.SerializerMethodField()
    on_behalf_of = serializers.UUIDField(source="on_behalf_of.public_id", read_only=True, allow_null=True)
    delegated_from = serializers.SerializerMethodField()
    summary = serializers.SerializerMethodField()

    class Meta:
        model = WorkflowTask
        fields = ["id", "instance", "step", "status", "comment", "decided_at", "created_at", "escalated", "escalated_at",
                  "reminded_at", "on_behalf_of", "delegated_from", "summary"]
        read_only_fields = fields

    @extend_schema_field(serializers.DictField(child=serializers.CharField(), allow_null=True))
    def get_summary(self, task):
        return registry.describe(task.instance)

    @extend_schema_field(serializers.BooleanField())
    def get_escalated(self, task) -> bool:
        return task.escalated_at is not None

    @extend_schema_field(serializers.UUIDField(allow_null=True))
    def get_delegated_from(self, task):
        """Le délégant dont la tâche m'est confiée (période en cours), sinon null."""
        reach = self.context.get("reach")
        delegator = reach.delegator_for(task) if reach is not None and task.status == "pending" else None
        return delegator.public_id if delegator else None


class TaskDecisionSerializer(serializers.Serializer):
    comment = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")


class DelegationSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(source="public_id", read_only=True)
    delegator = serializers.UUIDField(source="delegator.public_id", read_only=True)
    delegator_email = serializers.EmailField(source="delegator.email", read_only=True)
    delegate = serializers.UUIDField(source="delegate.public_id", read_only=True)
    delegate_email = serializers.EmailField(source="delegate.email", read_only=True)
    direction = serializers.SerializerMethodField()
    active = serializers.SerializerMethodField()

    class Meta:
        model = WorkflowDelegation
        fields = ["id", "delegator", "delegator_email", "delegate", "delegate_email", "valid_from", "valid_to", "revoked_at",
                  "created_at", "direction", "active"]
        read_only_fields = fields

    @extend_schema_field(serializers.ChoiceField(choices=["given", "received"]))
    def get_direction(self, d) -> str:
        user = self.context["request"].user
        return "given" if d.delegator_id == user.id else "received"

    @extend_schema_field(serializers.BooleanField())
    def get_active(self, d) -> bool:
        return d.revoked_at is None and d.valid_from <= date.today() <= d.valid_to


class DelegationCreateSerializer(serializers.Serializer):
    """Le délégant est TOUJOURS l'utilisateur connecté : aucun champ ne permet de déléguer pour autrui."""

    delegate = serializers.UUIDField(required=False)
    delegate_email = serializers.EmailField(required=False)
    valid_from = serializers.DateField()
    valid_to = serializers.DateField()

    def validate(self, attrs):
        if ("delegate" in attrs) == ("delegate_email" in attrs):
            raise serializers.ValidationError("Indiquer le délégué par `delegate` OU `delegate_email`.")
        return attrs
