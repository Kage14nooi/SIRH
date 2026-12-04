from rest_framework import serializers

from .models import PayrollCalculation, PayrollPeriod, PayrollRun, Payslip, PayslipLine
from apps.localization.models import RuleSet


class PeriodSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(source="public_id", read_only=True)

    class Meta:
        model = PayrollPeriod
        fields = ["id", "start_date", "end_date", "status"]
        read_only_fields = ["id", "status"]


class RunSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(source="public_id", read_only=True)
    period = serializers.UUIDField(source="period.public_id", read_only=True)
    rule_set = serializers.SerializerMethodField()
    fictional_rules = serializers.BooleanField(source="rule_set.is_fictional", read_only=True)

    class Meta:
        model = PayrollRun
        fields = ["id", "period", "is_simulation", "status", "rule_set", "fictional_rules", "error_summary",
                  "reject_reason", "calculated_at", "submitted_at", "approved_at", "paid_at", "closed_at", "created_at"]
        read_only_fields = fields

    def get_rule_set(self, run) -> str:
        return f"{run.rule_set.country_code}/v{run.rule_set.version}"


class RunCreateSerializer(serializers.Serializer):
    period = serializers.UUIDField()
    is_simulation = serializers.BooleanField(default=False)


class OvertimeSerializer(serializers.Serializer):
    tier = serializers.CharField(max_length=40)
    hours = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=0)


class ElementSerializer(serializers.Serializer):
    code = serializers.CharField(max_length=40)
    label = serializers.CharField(max_length=150)
    category = serializers.ChoiceField(choices=["bonus", "allowance", "benefit_in_kind", "deduction"])
    kind = serializers.ChoiceField(choices=["fixed_amount", "percent_of_base", "per_hour", "per_day"])
    amount = serializers.DecimalField(max_digits=18, decimal_places=4, min_value=0, required=False)
    rate = serializers.DecimalField(max_digits=9, decimal_places=6, min_value=0, required=False)
    quantity = serializers.DecimalField(max_digits=10, decimal_places=2, min_value=0, required=False)


class EmployeeInputSerializer(serializers.Serializer):
    """Saisie d'un salarié. La période et la devise sont IMPOSÉES par le système : elles ne se saisissent pas.
    Les montants sont des Decimal (jamais float). Le moteur revalide tout : cette couche décrit, elle n'autorise rien."""

    employee_ref = serializers.IntegerField(min_value=1)
    base_salary = serializers.DecimalField(max_digits=18, decimal_places=4, min_value=0)
    working_days = serializers.DecimalField(max_digits=6, decimal_places=2, min_value=0)
    unpaid_absence_days = serializers.DecimalField(max_digits=6, decimal_places=2, min_value=0, required=False, default=0)
    standard_hours = serializers.DecimalField(max_digits=8, decimal_places=2, min_value=0, required=False, allow_null=True)
    overtime = OvertimeSerializer(many=True, required=False)
    elements = ElementSerializer(many=True, required=False)


class InputsSerializer(serializers.Serializer):
    employees = EmployeeInputSerializer(many=True, allow_empty=False, max_length=5000)


class RejectSerializer(serializers.Serializer):
    reason = serializers.CharField(max_length=500)


class PaySerializer(serializers.Serializer):
    reference = serializers.CharField(max_length=100)


class PayslipLineSerializer(serializers.ModelSerializer):
    regularizes_line = serializers.IntegerField(source="regularizes_line_id", read_only=True)

    class Meta:
        model = PayslipLine
        fields = ["id", "line_no", "code", "label", "kind", "category", "base_amount", "rate", "amount", "rule_ref", "regularizes_line"]
        read_only_fields = fields


class PayslipSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(source="public_id", read_only=True)

    class Meta:
        model = Payslip
        fields = ["id", "employee_ref", "currency_code", "gross_amount", "net_amount", "employer_cost"]
        read_only_fields = fields


class PayslipDetailSerializer(PayslipSerializer):
    lines = PayslipLineSerializer(many=True, read_only=True)
    run = serializers.UUIDField(source="run.public_id", read_only=True)

    class Meta(PayslipSerializer.Meta):
        fields = PayslipSerializer.Meta.fields + ["run", "lines"]
        read_only_fields = fields


class CalculationSerializer(serializers.ModelSerializer):
    rule_set = serializers.SerializerMethodField()

    class Meta:
        model = PayrollCalculation
        fields = ["attempt", "employee_ref", "period_start", "period_end", "inputs", "inputs_checksum", "rule_set",
                  "rules_checksum", "engine_version", "parameters", "trace", "lines", "totals", "controls", "has_errors", "created_at"]
        read_only_fields = fields

    def get_rule_set(self, calc) -> str:
        return f"{calc.rule_set.country_code}/v{calc.rule_set.version}"


class RegularizationCreateSerializer(serializers.Serializer):
    original_line = serializers.IntegerField(min_value=1)
    target_period = serializers.UUIDField()
    kind = serializers.ChoiceField(choices=["earning", "deduction"])
    category = serializers.ChoiceField(choices=["base_salary", "bonus", "allowance", "benefit_in_kind", "overtime", "deduction"])
    amount = serializers.DecimalField(max_digits=18, decimal_places=4)
    reason = serializers.CharField(max_length=500)


class RuleSetSerializer(serializers.ModelSerializer):
    class Meta:
        model = RuleSet
        fields = ["country_code", "version", "valid_from", "valid_to", "currency_code", "status", "payroll_status",
                  "source_url", "is_fictional", "rounding_mode", "rounding_scope"]
        read_only_fields = fields
