from drf_spectacular.types import OpenApiTypes
from drf_spectacular.utils import extend_schema_field
from rest_framework import serializers

from .models import Assignment, Employee, EmployeeSensitive


def _uuid(obj, attr):
    related = getattr(obj, attr, None)
    return related.public_id if related is not None else None


class AssignmentSerializer(serializers.ModelSerializer):
    establishment = serializers.SerializerMethodField()
    department = serializers.SerializerMethodField()
    position = serializers.SerializerMethodField()
    manager = serializers.SerializerMethodField()

    class Meta:
        model = Assignment
        fields = ["establishment", "department", "position", "manager", "valid_from", "valid_to"]
        read_only_fields = fields

    @extend_schema_field(OpenApiTypes.OBJECT)
    def get_establishment(self, a):
        return {"id": a.establishment.public_id, "code": a.establishment.code, "name": a.establishment.name}

    @extend_schema_field(OpenApiTypes.OBJECT)
    def get_department(self, a):
        return {"id": a.department.public_id, "code": a.department.code, "name": a.department.name}

    @extend_schema_field(OpenApiTypes.OBJECT)
    def get_position(self, a):
        return {"id": a.position.public_id, "code": a.position.code, "title": a.position.title}

    @extend_schema_field(OpenApiTypes.OBJECT)
    def get_manager(self, a):
        return None if a.manager is None else {"id": a.manager.public_id, "matricule": a.manager.matricule, "name": a.manager.full_name}


class EmployeeListSerializer(serializers.ModelSerializer):
    id = serializers.UUIDField(source="public_id", read_only=True)
    assignment = serializers.SerializerMethodField()

    class Meta:
        model = Employee
        fields = ["id", "matricule", "first_name", "last_name", "work_email", "status", "hire_date", "exit_date", "assignment"]
        read_only_fields = fields

    @extend_schema_field(AssignmentSerializer(allow_null=True))
    def get_assignment(self, employee):
        assignments = self.context.get("assignments", {})
        found = assignments.get(employee.id)
        return AssignmentSerializer(found).data if found else None


class EmployeeDetailSerializer(EmployeeListSerializer):
    class Meta(EmployeeListSerializer.Meta):
        fields = EmployeeListSerializer.Meta.fields + [
            "birth_date", "nationality_country_code", "phone", "address_line", "postal_code", "city", "country_code",
            "exit_reason", "has_account", "version"]
        read_only_fields = fields

    has_account = serializers.SerializerMethodField()

    @extend_schema_field(OpenApiTypes.BOOL)
    def get_has_account(self, employee):
        return employee.user_id is not None


class EmployeeCreateSerializer(serializers.Serializer):
    matricule = serializers.CharField(max_length=30)
    first_name = serializers.CharField(max_length=100)
    last_name = serializers.CharField(max_length=100)
    birth_date = serializers.DateField(required=False, allow_null=True)
    nationality_country_code = serializers.RegexField(r"^[A-Z]{2}$", required=False, allow_null=True)
    work_email = serializers.EmailField(required=False, allow_null=True)
    phone = serializers.CharField(max_length=40, required=False, allow_null=True)
    address_line = serializers.CharField(max_length=255, required=False, allow_null=True)
    postal_code = serializers.CharField(max_length=20, required=False, allow_null=True)
    city = serializers.CharField(max_length=100, required=False, allow_null=True)
    country_code = serializers.RegexField(r"^[A-Z]{2}$", required=False, allow_null=True)


class EmployeeUpdateSerializer(EmployeeCreateSerializer):
    matricule = None  # le matricule ne change pas
    first_name = serializers.CharField(max_length=100, required=False)
    last_name = serializers.CharField(max_length=100, required=False)
    version = serializers.IntegerField(required=False, min_value=1)


class HireSerializer(serializers.Serializer):
    hire_date = serializers.DateField()


class ExitSerializer(serializers.Serializer):
    exit_date = serializers.DateField()
    reason = serializers.CharField(max_length=255, required=False, allow_blank=True)


class LinkUserSerializer(serializers.Serializer):
    email = serializers.EmailField()


class AssignSerializer(serializers.Serializer):
    establishment = serializers.UUIDField()
    department = serializers.UUIDField()
    position = serializers.UUIDField()
    manager = serializers.UUIDField(required=False, allow_null=True)
    valid_from = serializers.DateField()


class SensitiveWriteSerializer(serializers.Serializer):
    national_id = serializers.CharField(max_length=40, required=False, allow_null=True, allow_blank=True)
    iban = serializers.CharField(max_length=40, required=False, allow_null=True, allow_blank=True)


class SensitiveReadSerializer(serializers.ModelSerializer):
    """Valeurs MASQUÉES uniquement : aucun point d'API ne renvoie une valeur en clair."""

    national_id = serializers.SerializerMethodField()
    iban = serializers.SerializerMethodField()

    class Meta:
        model = EmployeeSensitive
        fields = ["national_id", "iban"]
        read_only_fields = fields

    @extend_schema_field(OpenApiTypes.OBJECT)
    def get_national_id(self, r):
        return {"set": bool(r.national_id_last4), "last4": r.national_id_last4}

    @extend_schema_field(OpenApiTypes.OBJECT)
    def get_iban(self, r):
        return {"set": bool(r.iban_last4), "last4": r.iban_last4}
