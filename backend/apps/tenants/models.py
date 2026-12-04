import uuid

from django.core.validators import RegexValidator
from django.db import models

from apps.core.models import TenantModel


class Company(models.Model):
    """Le tenant. Seul modèle métier hors `TenantModel` (c'est la racine d'isolation)."""

    STATUS_CHOICES = [("active", "active"), ("suspended", "suspended"), ("archived", "archived")]

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    name = models.CharField(max_length=150)
    legal_name = models.CharField(max_length=200, null=True, blank=True)
    registration_number = models.CharField(max_length=60, null=True, blank=True)
    # Juridiction : détermine le pack pays. FK vers la table de référence `country` à venir (phase 5).
    country_code = models.CharField(
        max_length=2, db_index=True, validators=[RegexValidator(r"^[A-Z]{2}$")]
    )
    payroll_currency_code = models.CharField(
        max_length=3, validators=[RegexValidator(r"^[A-Z]{3}$")]
    )
    default_language_code = models.CharField(max_length=10)
    timezone = models.CharField(max_length=64)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="active")
    allow_concurrent_contracts = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    version = models.PositiveIntegerField(default=1)

    class Meta:
        db_table = "company"
        constraints = [
            models.CheckConstraint(
                condition=models.Q(status__in=["active", "suspended", "archived"]),
                name="ck_company_status",
            )
        ]

    def __str__(self):
        return self.name


class Establishment(TenantModel):
    STATUS_CHOICES = [("active", "active"), ("closed", "closed")]

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    code = models.CharField(max_length=30)
    name = models.CharField(max_length=150)
    country_code = models.CharField(max_length=2, null=True, blank=True)  # NULL = pays de l'entreprise
    timezone = models.CharField(max_length=64, null=True, blank=True)  # NULL = fuseau de l'entreprise
    address = models.CharField(max_length=255, null=True, blank=True)
    city = models.CharField(max_length=100, null=True, blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="active")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    version = models.PositiveIntegerField(default=1)

    class Meta:
        db_table = "establishment"
        constraints = [
            models.UniqueConstraint(fields=["company", "code"], name="uq_establishment_code"),
            models.UniqueConstraint(fields=["company", "id"], name="uq_establishment_tenant"),
            models.CheckConstraint(
                condition=models.Q(status__in=["active", "closed"]), name="ck_establishment_status"
            ),
        ]
