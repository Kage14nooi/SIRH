import uuid

from django.contrib.auth.base_user import AbstractBaseUser, BaseUserManager
from django.db import models
from django.db.models.functions import Coalesce

from apps.core.models import TenantModel
from apps.core.tenant_context import require_tenant_id


class UserManager(BaseUserManager):
    def create_user(self, email, password=None, **extra):
        if not email:
            raise ValueError("Email requis.")
        user = self.model(email=email.strip().lower(), **extra)
        if password:
            user.set_password(password)
        user.save(using=self._db)
        return user


class User(AbstractBaseUser):
    """Compte de connexion GLOBAL (hors tenant) : il accède aux entreprises via `Membership`."""

    STATUS_CHOICES = [(s, s) for s in ("invited", "active", "locked", "disabled")]

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    email = models.EmailField(max_length=254, unique=True)
    # Hash Argon2 ; NULL tant que l'invitation n'est pas activée.
    password = models.CharField(max_length=255, null=True, blank=True, db_column="password_hash")
    first_name = models.CharField(max_length=100, blank=True, default="")
    last_name = models.CharField(max_length=100, blank=True, default="")
    language_code = models.CharField(max_length=10, null=True, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="invited")
    totp_enabled = models.BooleanField(default=False)
    totp_secret_enc = models.BinaryField(null=True, blank=True, editable=False)  # chiffré, jamais en clair
    totp_last_step = models.BigIntegerField(default=0)  # dernier pas TOTP accepté (anti-rejeu)
    failed_login_count = models.PositiveSmallIntegerField(default=0)
    locked_until = models.DateTimeField(null=True, blank=True)
    last_login = models.DateTimeField(null=True, blank=True, db_column="last_login_at")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    USERNAME_FIELD = "email"
    EMAIL_FIELD = "email"
    objects = UserManager()

    class Meta:
        db_table = "app_user"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(status__in=["invited", "active", "locked", "disabled"]),
                name="ck_app_user_status",
            )
        ]

    @property
    def is_active(self):  # une session d'un compte désactivé/verrouillé est invalidée
        return self.status == "active"

    def __str__(self):
        return self.email


class UserRecoveryCode(models.Model):
    """Codes de secours 2FA : seul le hash est stocké, usage unique."""

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="recovery_codes")
    code_hash = models.CharField(max_length=64)
    used_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        db_table = "user_recovery_code"


class UserSession(models.Model):
    """Session active d'un utilisateur, pour la LISTER et la RÉVOQUER (le cache de session ne sait pas énumérer par
    utilisateur). La clé de session est un secret : stockée CHIFFRÉE (déchiffrée seulement pour révoquer) ;
    `session_hash` (SHA-256) sert à reconnaître la session courante sans exposer la clé.
    """

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="sessions")
    session_hash = models.CharField(max_length=64, unique=True)
    session_key_enc = models.BinaryField(editable=False)
    ip_address = models.CharField(max_length=45, null=True, blank=True)
    user_agent = models.CharField(max_length=200, blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)
    last_seen_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "user_session"
        indexes = [models.Index(fields=["user", "created_at"], name="ix_user_session_user")]


class UserToken(models.Model):
    """Jeton à usage unique (invitation, réinitialisation). Seul le hash SHA-256 est stocké."""

    PURPOSES = [("invite", "invite"), ("reset", "reset")]

    user = models.ForeignKey(User, on_delete=models.CASCADE, related_name="tokens")
    purpose = models.CharField(max_length=10, choices=PURPOSES)
    token_hash = models.CharField(max_length=64, unique=True)
    expires_at = models.DateTimeField()
    used_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "user_token"
        indexes = [models.Index(fields=["user", "purpose"], name="ix_user_token_user")]


class Permission(models.Model):
    """Catalogue global des permissions (défini par le code, synchronisé en base)."""

    code = models.CharField(max_length=100, unique=True)  # module.ressource.action
    module = models.CharField(max_length=40)
    description = models.CharField(max_length=255, blank=True, default="")

    class Meta:
        db_table = "permission"


class AccessRole(TenantModel):
    name = models.CharField(max_length=80)
    is_system = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "access_role"
        constraints = [models.UniqueConstraint(fields=["company", "name"], name="uq_role_name")]


class RolePermission(TenantModel):
    role = models.ForeignKey(AccessRole, on_delete=models.CASCADE, related_name="role_permissions")
    permission = models.ForeignKey(Permission, on_delete=models.PROTECT, related_name="+")

    class Meta:
        db_table = "role_permission"
        constraints = [models.UniqueConstraint(fields=["role", "permission"], name="uq_role_permission")]

    def save(self, *args, **kwargs):
        if self.company_id is None:
            self.company_id = require_tenant_id()
        if self.role.company_id != self.company_id:
            raise PermissionError("Rôle d'un autre tenant.")
        super().save(*args, **kwargs)


class Membership(TenantModel):
    """Accès d'un utilisateur à une entreprise : rôle + périmètre."""

    SCOPE_CHOICES = [(s, s) for s in ("company", "establishment", "department", "subordinates", "self")]
    STATUS_CHOICES = [(s, s) for s in ("invited", "active", "suspended", "revoked")]

    user = models.ForeignKey(User, on_delete=models.PROTECT, related_name="memberships")
    role = models.ForeignKey(AccessRole, on_delete=models.PROTECT, related_name="memberships")
    scope_type = models.CharField(max_length=20, choices=SCOPE_CHOICES, default="company")
    establishment = models.ForeignKey(
        "tenants.Establishment", null=True, blank=True, on_delete=models.PROTECT, related_name="+"
    )
    department_id = models.BigIntegerField(null=True, blank=True)  # FK ajoutée en phase 2 (organization)
    scope_key = models.GeneratedField(
        expression=Coalesce("establishment_id", "department_id", 0),
        output_field=models.BigIntegerField(),
        db_persist=True,
    )
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="invited")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "membership"
        indexes = [models.Index(fields=["user", "status"], name="ix_membership_user")]
        constraints = [
            models.UniqueConstraint(
                fields=["company", "user", "role", "scope_type", "scope_key"], name="uq_membership_scope"
            ),
            models.CheckConstraint(
                condition=models.Q(status__in=["invited", "active", "suspended", "revoked"]),
                name="ck_membership_status",
            ),
            models.CheckConstraint(
                condition=(
                    models.Q(scope_type="establishment", establishment__isnull=False, department_id__isnull=True)
                    | models.Q(scope_type="department", department_id__isnull=False, establishment__isnull=True)
                    | models.Q(
                        scope_type__in=["company", "subordinates", "self"],
                        establishment__isnull=True,
                        department_id__isnull=True,
                    )
                ),
                name="ck_membership_scope",
            ),
        ]

    def save(self, *args, **kwargs):
        if self.company_id is None:
            self.company_id = require_tenant_id()
        if self.role.company_id != self.company_id:
            raise PermissionError("Rôle d'un autre tenant.")
        if self.establishment_id is not None and self.establishment.company_id != self.company_id:
            raise PermissionError("Établissement d'un autre tenant.")
        super().save(*args, **kwargs)
