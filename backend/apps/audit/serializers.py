from rest_framework import serializers

from .models import AuditLog


class AuditLogSerializer(serializers.ModelSerializer):
    class Meta:
        model = AuditLog
        fields = [
            "id", "occurred_at", "user_id", "action", "object_type", "object_id",
            "changes", "ip_address", "request_id",
        ]
        read_only_fields = fields
