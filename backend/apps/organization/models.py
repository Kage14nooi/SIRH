import uuid

from django.db import models

from apps.core.models import TenantModel


class Department(TenantModel):
    """Département : arbre par entreprise. `establishment` NULL = transversal."""

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    establishment = models.ForeignKey("tenants.Establishment", null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    parent = models.ForeignKey("self", null=True, blank=True, on_delete=models.PROTECT, related_name="children")
    code = models.CharField(max_length=30)
    name = models.CharField(max_length=150)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    version = models.PositiveIntegerField(default=1)

    class Meta:
        db_table = "department"
        constraints = [
            models.UniqueConstraint(fields=["company", "code"], name="uq_department_code"),
            models.UniqueConstraint(fields=["company", "id"], name="uq_department_tenant"),
        ]


class JobPosition(TenantModel):
    """Catalogue des postes."""

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    code = models.CharField(max_length=30)
    title = models.CharField(max_length=150)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    version = models.PositiveIntegerField(default=1)

    class Meta:
        db_table = "job_position"
        constraints = [
            models.UniqueConstraint(fields=["company", "code"], name="uq_position_code"),
            models.UniqueConstraint(fields=["company", "id"], name="uq_position_tenant"),
        ]
