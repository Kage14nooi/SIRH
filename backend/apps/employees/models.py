import uuid

from django.conf import settings
from django.db import models

from apps.core.models import TenantModel


class Employee(TenantModel):
    """Dossier employé (données non sensibles). Cycle de vie : candidate -> hired -> active <-> suspended -> exited."""

    STATUS = [(s, s) for s in ("candidate", "hired", "active", "suspended", "exited")]

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    matricule = models.CharField(max_length=30)
    first_name = models.CharField(max_length=100)
    last_name = models.CharField(max_length=100)
    birth_date = models.DateField(null=True, blank=True)
    nationality_country_code = models.CharField(max_length=2, null=True, blank=True)
    work_email = models.EmailField(max_length=254, null=True, blank=True)
    phone = models.CharField(max_length=40, null=True, blank=True)
    address_line = models.CharField(max_length=255, null=True, blank=True)
    postal_code = models.CharField(max_length=20, null=True, blank=True)
    city = models.CharField(max_length=100, null=True, blank=True)
    country_code = models.CharField(max_length=2, null=True, blank=True)  # pays de résidence
    status = models.CharField(max_length=20, choices=STATUS, default="candidate")
    hire_date = models.DateField(null=True, blank=True)
    exit_date = models.DateField(null=True, blank=True)
    exit_reason = models.CharField(max_length=255, null=True, blank=True)
    user = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    version = models.PositiveIntegerField(default=1)

    class Meta:
        db_table = "employee"
        indexes = [models.Index(fields=["company", "last_name", "first_name"], name="ix_employee_name"),
                   models.Index(fields=["company", "status"], name="ix_employee_status")]
        constraints = [
            models.UniqueConstraint(fields=["company", "matricule"], name="uq_employee_matricule"),
            models.UniqueConstraint(fields=["company", "id"], name="uq_employee_tenant"),
            models.UniqueConstraint(fields=["company", "user"], name="uq_employee_user"),
            models.CheckConstraint(condition=models.Q(status__in=["candidate", "hired", "active", "suspended", "exited"]),
                                   name="ck_employee_status"),
            models.CheckConstraint(condition=models.Q(exit_date__isnull=True) | models.Q(hire_date__isnull=True)
                                   | models.Q(exit_date__gte=models.F("hire_date")), name="ck_employee_exit"),
            models.CheckConstraint(condition=~models.Q(status="exited") | models.Q(exit_date__isnull=False), name="ck_employee_exited"),
            models.CheckConstraint(condition=models.Q(status__in=["candidate"]) | models.Q(hire_date__isnull=False),
                                   name="ck_employee_hired_has_date"),
        ]

    @property
    def full_name(self):
        return f"{self.first_name} {self.last_name}".strip()


class EmployeeSensitive(TenantModel):
    """Données sensibles chiffrées (accès séparé). L'empreinte aveugle permet l'unicité sans déchiffrer."""

    employee = models.OneToOneField(Employee, on_delete=models.PROTECT, related_name="sensitive")
    national_id_enc = models.BinaryField(null=True, blank=True)
    national_id_hash = models.CharField(max_length=64, null=True, blank=True)
    national_id_last4 = models.CharField(max_length=4, null=True, blank=True)  # affichage masqué, sans déchiffrer
    iban_enc = models.BinaryField(null=True, blank=True)
    iban_last4 = models.CharField(max_length=4, null=True, blank=True)
    enc_key_version = models.PositiveSmallIntegerField(default=1)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "employee_sensitive"
        constraints = [models.UniqueConstraint(fields=["company", "national_id_hash"], name="uq_sensitive_national_id")]


class Assignment(TenantModel):
    """Affectation datée : un employé a au plus une affectation ouverte (valid_to NULL). Jamais modifiée : on la clôt."""

    employee = models.ForeignKey(Employee, on_delete=models.PROTECT, related_name="assignments")
    establishment = models.ForeignKey("tenants.Establishment", on_delete=models.PROTECT, related_name="+")
    department = models.ForeignKey("organization.Department", on_delete=models.PROTECT, related_name="+")
    position = models.ForeignKey("organization.JobPosition", on_delete=models.PROTECT, related_name="+")
    manager = models.ForeignKey(Employee, null=True, blank=True, on_delete=models.PROTECT, related_name="reports")
    valid_from = models.DateField()
    valid_to = models.DateField(null=True, blank=True)
    open_flag = models.GeneratedField(expression=models.Case(models.When(valid_to__isnull=True, then=models.Value(1)), default=None,
                                                             output_field=models.IntegerField(null=True)),
                                      output_field=models.IntegerField(null=True), db_persist=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "assignment"
        indexes = [models.Index(fields=["company", "department", "valid_to"], name="ix_assignment_dept"),
                   models.Index(fields=["company", "manager", "valid_to"], name="ix_assignment_manager")]
        constraints = [
            models.UniqueConstraint(fields=["company", "employee", "valid_from"], name="uq_assignment_from"),
            models.UniqueConstraint(fields=["employee", "open_flag"], name="uq_assignment_open"),
            models.CheckConstraint(condition=models.Q(valid_to__isnull=True) | models.Q(valid_to__gte=models.F("valid_from")),
                                   name="ck_assignment_dates"),
            models.CheckConstraint(condition=models.Q(manager__isnull=True) | ~models.Q(manager=models.F("employee")),
                                   name="ck_assignment_not_self"),
        ]
