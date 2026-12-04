from rest_framework import serializers

from .connectors import registry
from .models import (
    BIOMETRIC, AttendanceAnomaly, AttendanceCorrection, AttendanceEvent, AttendancePolicy, BiometricConsent,
    DailyAttendance, Device, DeviceUserMapping,
)


class ConnectorSerializer(serializers.Serializer):
    vendor = serializers.CharField()
    label = serializers.CharField()
    models = serializers.ListField(child=serializers.CharField())
    supports_push = serializers.BooleanField()
    supports_pull = serializers.BooleanField()
    config_keys = serializers.ListField(child=serializers.CharField())


class DeviceSerializer(serializers.ModelSerializer):
    """Lecture seule. AUCUN secret : ni le secret de signature, ni les identifiants d'interrogation, jamais."""

    id = serializers.UUIDField(source="public_id", read_only=True)
    establishment = serializers.UUIDField(source="establishment.public_id", read_only=True)

    class Meta:
        model = Device
        fields = ["id", "establishment", "name", "vendor", "model", "serial_number", "transport", "status", "timezone",
                  "config", "firmware_version", "last_seen_at", "last_sync_at", "consecutive_failures", "last_error",
                  "clock_offset_seconds", "secret_version", "created_at"]
        read_only_fields = fields


class DeviceCreateSerializer(serializers.Serializer):
    establishment = serializers.UUIDField()
    name = serializers.CharField(max_length=120)
    vendor = serializers.CharField(max_length=40)
    model = serializers.CharField(max_length=80, required=False, allow_blank=True, default="")
    serial_number = serializers.CharField(max_length=80)
    transport = serializers.ChoiceField(choices=["push", "pull"], default="push")
    timezone = serializers.CharField(max_length=64, required=False, allow_blank=True, default="")
    config = serializers.DictField(required=False, default=dict)
    pull_credential = serializers.CharField(max_length=500, required=False, write_only=True, allow_blank=False)


class DeviceUpdateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=120, required=False)
    timezone = serializers.CharField(max_length=64, required=False, allow_blank=True)
    config = serializers.DictField(required=False)
    firmware_version = serializers.CharField(max_length=40, required=False, allow_blank=True)
    pull_credential = serializers.CharField(max_length=500, required=False, write_only=True)


class DeviceWithSecretSerializer(DeviceSerializer):
    """Réponse de création/rotation UNIQUEMENT : le secret n'est montré qu'une fois, puis plus jamais."""

    secret = serializers.CharField(read_only=True)

    class Meta(DeviceSerializer.Meta):
        fields = DeviceSerializer.Meta.fields + ["secret"]
        read_only_fields = fields


class MappingSerializer(serializers.ModelSerializer):
    class Meta:
        model = DeviceUserMapping
        fields = ["id", "terminal_user_id", "employee_ref"]
        read_only_fields = ["id"]


class MappingCreateSerializer(serializers.Serializer):
    terminal_user_id = serializers.CharField(max_length=64)
    employee_ref = serializers.IntegerField(min_value=1)


class EventSerializer(serializers.ModelSerializer):
    id = serializers.IntegerField(read_only=True)
    device = serializers.UUIDField(source="device.public_id", read_only=True, allow_null=True)
    establishment = serializers.UUIDField(source="establishment.public_id", read_only=True)
    voided = serializers.SerializerMethodField()

    class Meta:
        model = AttendanceEvent
        fields = ["id", "device", "establishment", "terminal_user_id", "employee_ref", "occurred_at", "received_at",
                  "clock_skew_seconds", "direction", "verification_method", "source", "flags", "voided"]
        read_only_fields = fields

    def get_voided(self, event) -> bool:
        return event.voided_correction_id is not None


class PresenceSerializer(serializers.ModelSerializer):
    class Meta:
        model = DailyAttendance
        fields = ["employee_ref", "work_date", "first_in", "last_out", "worked_seconds", "intervals", "event_count",
                  "is_complete", "has_anomaly", "algorithm_version", "computed_at"]
        read_only_fields = fields


class AnomalySerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(source="public_id", read_only=True)
    device = serializers.UUIDField(source="device.public_id", read_only=True, allow_null=True)

    class Meta:
        model = AttendanceAnomaly
        fields = ["id", "kind", "severity", "device", "employee_ref", "work_date", "details", "status", "created_at",
                  "resolved_at", "resolution_note"]
        read_only_fields = fields


class AnomalyResolveSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=["resolved", "ignored"])
    note = serializers.CharField(max_length=500)


class CorrectionSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(source="public_id", read_only=True)
    establishment = serializers.UUIDField(source="establishment.public_id", read_only=True)

    class Meta:
        model = AttendanceCorrection
        fields = ["id", "establishment", "employee_ref", "kind", "target_event_id", "occurred_at", "direction", "reason",
                  "status", "requested_by_id", "decided_by_id", "decided_at", "decision_note", "resulting_event_id", "created_at"]
        read_only_fields = fields


class CorrectionCreateSerializer(serializers.Serializer):
    kind = serializers.ChoiceField(choices=["add_event", "void_event"])
    employee_ref = serializers.IntegerField(min_value=1, required=False)
    establishment = serializers.UUIDField(required=False)
    occurred_at = serializers.DateTimeField(required=False)
    direction = serializers.ChoiceField(choices=["in", "out"], required=False)
    target_event = serializers.IntegerField(min_value=1, required=False)
    reason = serializers.CharField(max_length=500)


class DecisionSerializer(serializers.Serializer):
    note = serializers.CharField(max_length=500, required=False, allow_blank=True, default="")


class PolicySerializer(serializers.ModelSerializer):
    establishment = serializers.UUIDField(source="establishment.public_id", read_only=True)

    class Meta:
        model = AttendancePolicy
        fields = ["establishment", "workday_cutoff", "min_gap_seconds", "max_shift_hours", "late_event_hours",
                  "silent_after_minutes", "clock_skew_tolerance_seconds", "future_tolerance_seconds", "infer_direction",
                  "biometric_allowed", "biometric_methods", "biometric_legal_basis_ref", "biometric_assessment_ref",
                  "biometric_consent_required", "on_privacy_violation", "retention_days"]
        read_only_fields = ["establishment"]


class ConsentSerializer(serializers.ModelSerializer):
    class Meta:
        model = BiometricConsent
        fields = ["id", "employee_ref", "method", "granted_at", "withdrawn_at", "evidence_ref"]
        read_only_fields = fields


class ConsentCreateSerializer(serializers.Serializer):
    employee_ref = serializers.IntegerField(min_value=1)
    method = serializers.ChoiceField(choices=list(BIOMETRIC))
    evidence_ref = serializers.CharField(max_length=255)
    granted_at = serializers.DateTimeField(required=False)


def connector_rows():
    return [{"vendor": c.vendor, "label": c.label, "models": list(c.models), "supports_push": c.supports_push,
             "supports_pull": c.supports_pull, "config_keys": list(c.config_keys)} for c in registry.available()]
