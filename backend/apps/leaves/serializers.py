from rest_framework import serializers

from .models import LeaveRequest, LeaveType


class LeaveTypeSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(source="public_id", read_only=True)

    class Meta:
        model = LeaveType
        fields = ["id", "code", "label", "is_paid", "requires_balance", "is_active"]
        read_only_fields = fields


class LeaveTypeCreateSerializer(serializers.Serializer):
    code = serializers.CharField(max_length=40)
    label = serializers.CharField(max_length=150)
    is_paid = serializers.BooleanField(default=True)
    requires_balance = serializers.BooleanField(default=True)


class LeaveTypeUpdateSerializer(serializers.Serializer):
    label = serializers.CharField(max_length=150, required=False)
    is_active = serializers.BooleanField(required=False)


class LeaveRequestSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(source="public_id", read_only=True)
    employee = serializers.UUIDField(source="employee.public_id", read_only=True)
    employee_matricule = serializers.CharField(source="employee.matricule", read_only=True)
    leave_type = serializers.UUIDField(source="leave_type.public_id", read_only=True)
    leave_type_code = serializers.CharField(source="leave_type.code", read_only=True)

    class Meta:
        model = LeaveRequest
        fields = ["id", "employee", "employee_matricule", "leave_type", "leave_type_code", "start_date", "end_date", "days", "status", "created_at"]
        read_only_fields = fields


class LeaveRequestCreateSerializer(serializers.Serializer):
    leave_type = serializers.UUIDField()
    start_date = serializers.DateField()
    end_date = serializers.DateField()
    days = serializers.DecimalField(max_digits=6, decimal_places=2)
    reason = serializers.CharField(max_length=255, required=False, allow_blank=True, default="")


class BalanceSerializer(serializers.Serializer):
    employee = serializers.UUIDField()
    leave_type = serializers.UUIDField()
    leave_type_code = serializers.CharField()
    balance = serializers.DecimalField(max_digits=8, decimal_places=2)
    pending = serializers.DecimalField(max_digits=8, decimal_places=2)
    available = serializers.DecimalField(max_digits=8, decimal_places=2)


class BalanceAdjustSerializer(serializers.Serializer):
    employee = serializers.UUIDField()
    leave_type = serializers.UUIDField()
    days = serializers.DecimalField(max_digits=7, decimal_places=2)
    reason = serializers.CharField(max_length=255)
    kind = serializers.ChoiceField(choices=["credit", "adjustment"], default="credit")
