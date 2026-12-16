from rest_framework import serializers

from .models import Department, JobPosition


class DepartmentSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(source="public_id", read_only=True)
    establishment = serializers.UUIDField(source="establishment.public_id", read_only=True, allow_null=True)
    parent = serializers.UUIDField(source="parent.public_id", read_only=True, allow_null=True)

    class Meta:
        model = Department
        fields = ["id", "code", "name", "establishment", "parent", "is_active", "version"]
        read_only_fields = fields


class DepartmentCreateSerializer(serializers.Serializer):
    code = serializers.CharField(max_length=30)
    name = serializers.CharField(max_length=150)
    establishment = serializers.UUIDField(required=False, allow_null=True)
    parent = serializers.UUIDField(required=False, allow_null=True)


class DepartmentUpdateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=150, required=False)
    establishment = serializers.UUIDField(required=False, allow_null=True)
    parent = serializers.UUIDField(required=False, allow_null=True)
    is_active = serializers.BooleanField(required=False)


class PositionSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(source="public_id", read_only=True)

    class Meta:
        model = JobPosition
        fields = ["id", "code", "title", "is_active", "version"]
        read_only_fields = fields


class PositionCreateSerializer(serializers.Serializer):
    code = serializers.CharField(max_length=30)
    title = serializers.CharField(max_length=150)


class PositionUpdateSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=150, required=False)
    is_active = serializers.BooleanField(required=False)
