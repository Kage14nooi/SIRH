from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from .models import Contract, ContractAmendment, ContractSalary, ContractType, ContractTypeRule


class RuleSerializer(serializers.ModelSerializer):
    class Meta:
        model = ContractTypeRule
        fields = ["kind", "value", "status", "source_url", "note"]
        read_only_fields = fields


class ContractTypeSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(source="public_id", read_only=True)
    rules = serializers.SerializerMethodField()

    class Meta:
        model = ContractType
        fields = ["id", "code", "label", "is_fixed_term", "is_active", "rules"]
        read_only_fields = fields

    @extend_schema_field(RuleSerializer(many=True))
    def get_rules(self, ctype):
        return RuleSerializer(ctype.rules.order_by("kind"), many=True).data


class ContractTypeCreateSerializer(serializers.Serializer):
    code = serializers.CharField(max_length=40)
    label = serializers.CharField(max_length=150)
    is_fixed_term = serializers.BooleanField(required=False, default=False)


class ContractTypeUpdateSerializer(serializers.Serializer):
    label = serializers.CharField(max_length=150, required=False)
    is_active = serializers.BooleanField(required=False)


class ContractSerializer(serializers.ModelSerializer):
    """Conditions du contrat SANS rémunération (droit distinct, sensible)."""

    id = serializers.UUIDField(source="public_id", read_only=True)
    employee = serializers.SerializerMethodField()
    establishment = serializers.SerializerMethodField()
    position = serializers.SerializerMethodField()
    contract_type = serializers.SerializerMethodField()
    status = serializers.ChoiceField(choices=Contract.STATUS, read_only=True)

    class Meta:
        model = Contract
        fields = ["id", "employee", "establishment", "position", "contract_type", "start_date", "end_date", "trial_end_date",
                  "working_time_rate", "currency_code", "status", "termination_reason", "version"]
        read_only_fields = fields

    @extend_schema_field(OpenApiTypes.OBJECT)
    def get_employee(self, c):
        return {"id": c.employee.public_id, "matricule": c.employee.matricule, "name": c.employee.full_name}

    @extend_schema_field(OpenApiTypes.OBJECT)
    def get_establishment(self, c):
        return {"id": c.establishment.public_id, "code": c.establishment.code, "name": c.establishment.name}

    @extend_schema_field(OpenApiTypes.OBJECT)
    def get_position(self, c):
        return None if c.position is None else {"id": c.position.public_id, "code": c.position.code, "title": c.position.title}

    @extend_schema_field(OpenApiTypes.OBJECT)
    def get_contract_type(self, c):
        return {"id": c.contract_type.public_id, "code": c.contract_type.code, "label": c.contract_type.label,
                "is_fixed_term": c.contract_type.is_fixed_term}


class ContractCreateSerializer(serializers.Serializer):
    employee = serializers.UUIDField()
    establishment = serializers.UUIDField()
    contract_type = serializers.UUIDField()
    position = serializers.UUIDField(required=False, allow_null=True)
    start_date = serializers.DateField()
    end_date = serializers.DateField(required=False, allow_null=True)
    trial_end_date = serializers.DateField(required=False, allow_null=True)
    working_time_rate = serializers.DecimalField(max_digits=5, decimal_places=4, required=False)
    currency_code = serializers.RegexField(r"^[A-Z]{3}$", required=False)


class ContractUpdateSerializer(serializers.Serializer):
    start_date = serializers.DateField(required=False)
    end_date = serializers.DateField(required=False, allow_null=True)
    trial_end_date = serializers.DateField(required=False, allow_null=True)
    working_time_rate = serializers.DecimalField(max_digits=5, decimal_places=4, required=False)
    currency_code = serializers.RegexField(r"^[A-Z]{3}$", required=False)
    version = serializers.IntegerField(required=False, min_value=1)


class TerminateSerializer(serializers.Serializer):
    termination_date = serializers.DateField()
    reason = serializers.CharField(max_length=255)


class SalarySerializer(serializers.ModelSerializer):
    base_amount = serializers.DecimalField(max_digits=18, decimal_places=4, coerce_to_string=True)

    class Meta:
        model = ContractSalary
        fields = ["base_amount", "period_unit", "valid_from", "valid_to", "change_reason"]
        read_only_fields = fields


class SalaryWriteSerializer(serializers.Serializer):
    base_amount = serializers.DecimalField(max_digits=18, decimal_places=4, min_value=0)  # Decimal : jamais de float
    period_unit = serializers.ChoiceField(choices=ContractSalary.UNITS)
    valid_from = serializers.DateField()
    reason = serializers.CharField(max_length=255, required=False, allow_blank=True)


class RuleWriteSerializer(serializers.Serializer):
    kind = serializers.ChoiceField(choices=ContractTypeRule.KINDS)
    value = serializers.IntegerField(min_value=0)
    status = serializers.ChoiceField(choices=ContractTypeRule.STATUS, default="draft")
    source_url = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")
    note = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")


class ExtendSerializer(serializers.Serializer):
    new_end_date = serializers.DateField()
    reason = serializers.CharField(max_length=255)


class CancelSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=255)


class AmendmentSerializer(serializers.ModelSerializer):
    class Meta:
        model = ContractAmendment
        fields = ["kind", "previous_end_date", "new_end_date", "reason", "created_at"]
        read_only_fields = fields
