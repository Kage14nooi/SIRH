from rest_framework import serializers

from .models import AccessRole, Membership, Permission


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=254)
    # Plafond : évite d'imposer un hachage Argon2 sur un corps de plusieurs Mo (déni de service).
    password = serializers.CharField(trim_whitespace=False, write_only=True, max_length=128)


class CodeSerializer(serializers.Serializer):
    code = serializers.CharField(max_length=32, trim_whitespace=True)


class DisableTwoFactorSerializer(serializers.Serializer):
    password = serializers.CharField(trim_whitespace=False, write_only=True)
    code = serializers.CharField(max_length=32)


class TokenPasswordSerializer(serializers.Serializer):
    """Activation de compte et confirmation de réinitialisation."""

    token = serializers.CharField(max_length=200)
    password = serializers.CharField(trim_whitespace=False, write_only=True, max_length=128)


class PasswordResetRequestSerializer(serializers.Serializer):
    email = serializers.EmailField(max_length=254)


class PermissionSerializer(serializers.ModelSerializer):
    class Meta:
        model = Permission
        fields = ["code", "module", "description"]
        read_only_fields = fields


class RoleSerializer(serializers.ModelSerializer):
    permissions = serializers.SerializerMethodField()

    class Meta:
        model = AccessRole
        fields = ["id", "name", "is_system", "permissions"]
        read_only_fields = fields

    def get_permissions(self, role) -> list[str]:
        return sorted(rp.permission.code for rp in role.role_permissions.all())


class RoleWriteSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=80, required=False)
    permissions = serializers.ListField(child=serializers.CharField(max_length=100), required=False)


class MembershipSerializer(serializers.ModelSerializer):
    user_email = serializers.EmailField(source="user.email", read_only=True)
    user_public_id = serializers.UUIDField(source="user.public_id", read_only=True)
    role_name = serializers.CharField(source="role.name", read_only=True)
    role_id = serializers.IntegerField(read_only=True)

    class Meta:
        model = Membership
        fields = ["id", "user_email", "user_public_id", "role_id", "role_name", "scope_type", "status"]
        read_only_fields = fields


class InviteSerializer(serializers.Serializer):
    email = serializers.EmailField()
    role_id = serializers.IntegerField()
    scope_type = serializers.ChoiceField(choices=["company", "subordinates", "self"], default="company")
    # Périmètres establishment/department : ouverts avec les modules organisation (phase 2).


class MembershipUpdateSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=["active", "suspended", "revoked"], required=False)
    role_id = serializers.IntegerField(required=False)


class PasswordChangeSerializer(serializers.Serializer):
    current_password = serializers.CharField(trim_whitespace=False, write_only=True, max_length=128)
    new_password = serializers.CharField(trim_whitespace=False, write_only=True, max_length=128)


class SessionSerializer(serializers.Serializer):
    id = serializers.UUIDField(source="public_id")
    ip_address = serializers.CharField(allow_null=True)
    user_agent = serializers.CharField()
    created_at = serializers.DateTimeField()
    last_seen_at = serializers.DateTimeField()
    current = serializers.BooleanField()
