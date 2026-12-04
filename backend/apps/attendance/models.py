"""Modèles du pointage. Tout hérite de TenantModel.

Principes de conception :
- AUCUNE donnée biométrique (gabarit, image, vecteur) n'est modélisée : seulement l'identifiant du terminal, l'heure,
  le sens et le LIBELLÉ du moyen utilisé (« fingerprint », « card »…). Un test d'architecture interdit les champs
  qui pourraient en contenir (voir core/tests/test_architecture.py).
- Journal brut (RawPunch) et événements (AttendanceEvent) : faits immuables ; seules exceptions contrôlées, le
  rattachement tardif à un salarié et l'annulation par correction approuvée.
- `employee_ref` : entier sans clé étrangère tant que le module Employés (phase 2) n'existe pas.
"""
import uuid

from datetime import time as dtime

from django.conf import settings
from django.db import models
from django.db.models import F, Q

from apps.core.models import TenantModel

METHODS = ("fingerprint", "face", "palm", "iris", "voice", "card", "pin", "qr", "manual", "unknown")
BIOMETRIC = ("fingerprint", "face", "palm", "iris", "voice")


class Immutable(Exception):
    """Écriture refusée : cette donnée est un fait enregistré."""


class AppendOnlyQuerySet(models.QuerySet):
    """Ferme les contournements par queryset : `update`, `delete` et `bulk_update` sont refusés (une garde sur l'instance
    ne couvre pas `Model.objects.filter(...).update(...)`). Deux portes étroites, nommées, pour les services dédiés :
    `purge()` (rétention) et `late_bind()` (rattachement tardif d'un identifiant de terminal à un salarié)."""

    def update(self, **kwargs):
        raise Immutable("Donnée en ajout seul : update() refusé.")

    def bulk_update(self, *args, **kwargs):
        raise Immutable("Donnée en ajout seul : bulk_update() refusé.")

    def delete(self):
        raise Immutable("Donnée en ajout seul : delete() refusé (la purge de rétention passe par purge()).")

    def purge(self):
        return self._raw_delete(self.db)

    def late_bind(self, **fields):
        return super().update(**fields)


def append_only_managers():
    from apps.core.managers import TenantManager

    return TenantManager.from_queryset(AppendOnlyQuerySet)(), models.Manager.from_queryset(AppendOnlyQuerySet)()


class Device(TenantModel):
    TRANSPORTS = [("push", "push"), ("pull", "pull")]
    STATUS = [(s, s) for s in ("pending", "active", "disabled", "retired")]

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    establishment = models.ForeignKey("tenants.Establishment", on_delete=models.PROTECT, related_name="+")
    name = models.CharField(max_length=120)
    vendor = models.CharField(max_length=40)      # identifiant du connecteur (registre)
    model = models.CharField(max_length=80, blank=True, default="")
    serial_number = models.CharField(max_length=80)
    transport = models.CharField(max_length=10, choices=TRANSPORTS, default="push")
    status = models.CharField(max_length=10, choices=STATUS, default="pending")
    timezone = models.CharField(max_length=64, blank=True, default="")  # vide = fuseau de l'établissement
    config = models.JSONField(default=dict, blank=True)                 # NON secret (adresse, etc.)
    firmware_version = models.CharField(max_length=40, blank=True, default="")
    # Secrets : jamais en clair, jamais renvoyés par l'API après leur création.
    secret_enc = models.BinaryField(editable=False)                      # signe les envois (push)
    secret_version = models.PositiveIntegerField(default=1)
    previous_secret_enc = models.BinaryField(null=True, blank=True, editable=False)  # valable jusqu'à l'expiration
    previous_secret_expires_at = models.DateTimeField(null=True, blank=True)
    pull_credential_enc = models.BinaryField(null=True, blank=True, editable=False)  # jeton pour interroger (pull)
    # Suivi d'exploitation
    last_seen_at = models.DateTimeField(null=True, blank=True)
    last_sync_at = models.DateTimeField(null=True, blank=True)
    sync_cursor = models.JSONField(null=True, blank=True)
    consecutive_failures = models.PositiveIntegerField(default=0)
    next_sync_at = models.DateTimeField(null=True, blank=True)
    last_error = models.CharField(max_length=300, blank=True, default="")
    clock_offset_seconds = models.IntegerField(null=True, blank=True)    # dérive mesurée de l'horloge du terminal
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "attendance_device"
        constraints = [
            models.UniqueConstraint(fields=["company", "serial_number"], name="uq_device_serial"),
            models.CheckConstraint(condition=Q(status__in=["pending", "active", "disabled", "retired"]), name="ck_device_status"),
            models.CheckConstraint(condition=Q(transport__in=["push", "pull"]), name="ck_device_transport"),
        ]


class DeviceUserMapping(TenantModel):
    """Correspondance EXPLICITE identifiant du terminal ↔ salarié (les terminaux ont leurs propres identifiants)."""

    device = models.ForeignKey(Device, on_delete=models.CASCADE, related_name="mappings")
    terminal_user_id = models.CharField(max_length=64)
    employee_ref = models.BigIntegerField()
    created_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "attendance_device_user"
        constraints = [models.UniqueConstraint(fields=["device", "terminal_user_id"], name="uq_device_terminal_user")]
        indexes = [models.Index(fields=["company", "employee_ref"], name="ix_mapping_employee")]


class RawPunch(TenantModel):
    """Journal brut (append-only) de ce que le terminal a envoyé, APRÈS projection sur une liste blanche de champs :
    jamais la charge utile d'origine. Un événement refusé y reste, avec son motif."""

    STATUS = [(s, s) for s in ("accepted", "duplicate", "rejected")]

    device = models.ForeignKey(Device, on_delete=models.PROTECT, related_name="raw_punches")
    batch_id = models.UUIDField()
    received_at = models.DateTimeField()
    payload = models.JSONField()  # {user_id, timestamp, direction, method, event_id} : liste blanche
    payload_hash = models.CharField(max_length=64)
    status = models.CharField(max_length=10, choices=STATUS)
    reject_reason = models.CharField(max_length=60, blank=True, default="")

    objects, unscoped = append_only_managers()  # update/delete refusés, même par queryset

    class Meta:
        db_table = "attendance_raw_punch"
        indexes = [models.Index(fields=["company", "device", "received_at"], name="ix_raw_device_time")]

    def save(self, *args, **kwargs):
        if self.pk:
            raise Immutable("Le journal brut est en ajout seul.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise Immutable("Le journal brut ne se supprime pas à l'unité : la purge de rétention passe par attendance.retention.")


class AttendanceEvent(TenantModel):
    """Pointage normalisé. Faits immuables ; seuls `employee_ref` (NULL → valeur) et `voided_correction` (NULL → valeur)
    peuvent être posés après coup, par des services dédiés."""

    DIRECTIONS = [("in", "in"), ("out", "out"), ("unknown", "unknown")]
    SOURCES = [("device", "device"), ("manual", "manual")]
    FACT_FIELDS = (
        "establishment_id", "device_id", "raw_id", "terminal_user_id", "occurred_at", "direction", "verification_method", "source",
        "dedup_key", "received_at", "clock_skew_seconds", "flags",
    )

    establishment = models.ForeignKey("tenants.Establishment", on_delete=models.PROTECT, related_name="+")  # fuseau et politique
    device = models.ForeignKey(Device, null=True, blank=True, on_delete=models.PROTECT, related_name="events")
    # Références sans contrainte en base : la purge de rétention supprime événements, corrections et journal brut
    # indépendamment les uns des autres ; une référence pendante après purge est voulue (minimisation des données).
    raw = models.ForeignKey(RawPunch, null=True, blank=True, on_delete=models.DO_NOTHING, db_constraint=False, related_name="events")
    terminal_user_id = models.CharField(max_length=64)
    employee_ref = models.BigIntegerField(null=True, blank=True)
    occurred_at = models.DateTimeField()  # UTC
    received_at = models.DateTimeField()
    clock_skew_seconds = models.IntegerField(null=True, blank=True)
    direction = models.CharField(max_length=10, choices=DIRECTIONS, default="unknown")
    verification_method = models.CharField(max_length=12, default="unknown")
    source = models.CharField(max_length=10, choices=SOURCES, default="device")
    dedup_key = models.CharField(max_length=64)
    flags = models.JSONField(default=list, blank=True)  # inferred_tz, ambiguous_local_time, late, …
    voided_correction = models.ForeignKey("AttendanceCorrection", null=True, blank=True, on_delete=models.DO_NOTHING, db_constraint=False, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    objects, unscoped = append_only_managers()  # update/delete refusés, même par queryset

    class Meta:
        db_table = "attendance_event"
        indexes = [
            models.Index(fields=["company", "employee_ref", "occurred_at"], name="ix_event_employee_time"),
            models.Index(fields=["company", "occurred_at"], name="ix_event_time"),
        ]
        constraints = [
            models.UniqueConstraint(fields=["company", "dedup_key"], name="uq_event_dedup"),
            models.CheckConstraint(condition=Q(direction__in=["in", "out", "unknown"]), name="ck_event_direction"),
            models.CheckConstraint(condition=Q(source__in=["device", "manual"]), name="ck_event_source"),
        ]

    def save(self, *args, **kwargs):
        if self.pk:
            old = AttendanceEvent.unscoped.get(pk=self.pk)
            changed = [f for f in self.FACT_FIELDS if getattr(old, f) != getattr(self, f)]
            if changed:
                raise Immutable(f"Pointage immuable (champs : {changed}).")
            if old.employee_ref is not None and old.employee_ref != self.employee_ref:
                raise Immutable("Le salarié rattaché à un pointage ne se change pas : annuler et recréer par correction.")
            if old.voided_correction_id is not None and old.voided_correction_id != self.voided_correction_id:
                raise Immutable("Un pointage annulé ne se réactive pas.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise Immutable("Un pointage ne se supprime pas : on l'annule par une correction approuvée.")


class AttendancePolicy(TenantModel):
    """Politique d'un établissement. Les valeurs par défaut sont TECHNIQUES (aucune durée légale) ; la biométrie est
    DÉSACTIVÉE par défaut et ne peut être activée qu'avec une base légale et une analyse d'impact RÉFÉRENCÉES."""

    ON_VIOLATION = [("flag", "flag"), ("reject", "reject")]

    establishment = models.OneToOneField("tenants.Establishment", on_delete=models.CASCADE, related_name="+")
    workday_cutoff = models.TimeField(default=dtime(0, 0))
    min_gap_seconds = models.PositiveIntegerField(default=60)            # double badgeage
    max_shift_hours = models.PositiveIntegerField(default=16)            # seuil d'anomalie, pas une règle légale
    late_event_hours = models.PositiveIntegerField(default=72)           # événement reçu longtemps après coup
    silent_after_minutes = models.PositiveIntegerField(default=120)      # terminal muet
    clock_skew_tolerance_seconds = models.PositiveIntegerField(default=300)
    future_tolerance_seconds = models.PositiveIntegerField(default=300)
    infer_direction = models.BooleanField(default=True)
    # --- Gouvernance biométrique (références et indicateurs, jamais de donnée biométrique) ---
    biometric_allowed = models.BooleanField(default=False)
    biometric_methods = models.JSONField(default=list, blank=True)       # sous-ensemble de BIOMETRIC
    biometric_legal_basis_ref = models.CharField(max_length=255, blank=True, default="")
    biometric_assessment_ref = models.CharField(max_length=255, blank=True, default="")  # analyse d'impact (AIPD/DPIA)
    biometric_consent_required = models.BooleanField(default=True)
    on_privacy_violation = models.CharField(max_length=10, choices=ON_VIOLATION, default="flag")
    # Rétention : NULL = aucune purge automatique. AUCUNE valeur par défaut : la durée est une décision de l'entreprise,
    # à valider juridiquement par pays.
    retention_days = models.PositiveIntegerField(null=True, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = "attendance_policy"
        constraints = [
            # Pas de biométrie sans base légale ET analyse d'impact référencées, même par accès SQL direct.
            models.CheckConstraint(
                condition=Q(biometric_allowed=False) | (~Q(biometric_legal_basis_ref="") & ~Q(biometric_assessment_ref="")),
                name="ck_policy_biometric_needs_references",
            ),
            models.CheckConstraint(condition=Q(on_privacy_violation__in=["flag", "reject"]), name="ck_policy_violation"),
        ]


class BiometricConsent(TenantModel):
    """Consentement (ou autre base) d'un salarié pour un moyen biométrique donné. Référence un justificatif ; ne
    contient aucune donnée biométrique."""

    employee_ref = models.BigIntegerField()
    method = models.CharField(max_length=12)
    granted_at = models.DateTimeField()
    withdrawn_at = models.DateTimeField(null=True, blank=True)
    evidence_ref = models.CharField(max_length=255)  # référence du justificatif signé
    recorded_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        db_table = "attendance_consent"
        indexes = [models.Index(fields=["company", "employee_ref", "method"], name="ix_consent_employee")]
        constraints = [
            models.CheckConstraint(condition=Q(method__in=list(BIOMETRIC)), name="ck_consent_method"),
            models.CheckConstraint(condition=~Q(evidence_ref=""), name="ck_consent_evidence"),
        ]


class AttendanceCorrection(TenantModel):
    """Correction manuelle TRACÉE : demande → décision par une AUTRE personne → effet. Jamais d'édition en place."""

    KINDS = [("add_event", "add_event"), ("void_event", "void_event")]
    STATUS = [(s, s) for s in ("pending", "approved", "rejected")]

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    establishment = models.ForeignKey("tenants.Establishment", on_delete=models.PROTECT, related_name="+")
    employee_ref = models.BigIntegerField()
    kind = models.CharField(max_length=12, choices=KINDS)
    target_event = models.ForeignKey(AttendanceEvent, null=True, blank=True, on_delete=models.DO_NOTHING, db_constraint=False, related_name="+")
    occurred_at = models.DateTimeField(null=True, blank=True)
    direction = models.CharField(max_length=10, blank=True, default="")
    reason = models.CharField(max_length=500)
    status = models.CharField(max_length=10, choices=STATUS, default="pending")
    requested_by = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.PROTECT, related_name="+")
    decided_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.PROTECT, related_name="+")
    decided_at = models.DateTimeField(null=True, blank=True)
    decision_note = models.CharField(max_length=500, blank=True, default="")
    resulting_event = models.ForeignKey(AttendanceEvent, null=True, blank=True, on_delete=models.DO_NOTHING, db_constraint=False, related_name="+")
    created_at = models.DateTimeField(auto_now_add=True)

    objects, unscoped = append_only_managers()  # update/delete refusés, même par queryset

    class Meta:
        db_table = "attendance_correction"
        constraints = [
            models.CheckConstraint(condition=Q(status__in=["pending", "approved", "rejected"]), name="ck_corr_status"),
            models.CheckConstraint(condition=~Q(reason=""), name="ck_corr_reason"),
            # Quatre yeux, imposés par la base : celui qui décide n'est pas celui qui demande.
            models.CheckConstraint(condition=Q(decided_by__isnull=True) | ~Q(decided_by=F("requested_by")), name="ck_corr_decider_distinct"),
            models.CheckConstraint(
                condition=(Q(kind="add_event", occurred_at__isnull=False, direction__in=["in", "out"], target_event__isnull=True))
                | (Q(kind="void_event", target_event__isnull=False)),
                name="ck_corr_kind_shape",
            ),
        ]

    def save(self, *args, **kwargs):
        if self.pk and AttendanceCorrection.unscoped.filter(pk=self.pk).exclude(status="pending").exists():
            raise Immutable("Une correction décidée est figée.")
        super().save(*args, **kwargs)

    def delete(self, *args, **kwargs):
        raise Immutable("Une correction ne se supprime pas (traçabilité).")


class AttendanceAnomaly(TenantModel):
    SEVERITY = [("info", "info"), ("warning", "warning"), ("error", "error")]
    STATUS = [("open", "open"), ("resolved", "resolved"), ("ignored", "ignored")]

    public_id = models.UUIDField(default=uuid.uuid4, unique=True, editable=False)
    kind = models.CharField(max_length=40)
    establishment = models.ForeignKey("tenants.Establishment", null=True, blank=True, on_delete=models.SET_NULL, related_name="+")  # périmètre de rétention
    severity = models.CharField(max_length=10, choices=SEVERITY, default="warning")
    device = models.ForeignKey(Device, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    employee_ref = models.BigIntegerField(null=True, blank=True)
    work_date = models.DateField(null=True, blank=True)
    event = models.ForeignKey(AttendanceEvent, null=True, blank=True, on_delete=models.DO_NOTHING, db_constraint=False, related_name="+")
    details = models.JSONField(default=dict, blank=True)  # jamais de donnée biométrique : noms de champs, compteurs
    signature = models.CharField(max_length=64)           # dédoublonnage : une même anomalie n'est créée qu'une fois
    status = models.CharField(max_length=10, choices=STATUS, default="open")
    created_at = models.DateTimeField(auto_now_add=True)
    resolved_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    resolved_at = models.DateTimeField(null=True, blank=True)
    resolution_note = models.CharField(max_length=500, blank=True, default="")

    class Meta:
        db_table = "attendance_anomaly"
        indexes = [models.Index(fields=["company", "status", "kind"], name="ix_anomaly_status")]
        constraints = [models.UniqueConstraint(fields=["company", "signature"], name="uq_anomaly_signature")]


class DailyAttendance(TenantModel):
    """Présence calculée d'un salarié pour un jour de travail. DÉRIVÉE : recalculable à tout moment depuis les événements."""

    establishment = models.ForeignKey("tenants.Establishment", null=True, on_delete=models.SET_NULL, related_name="+")  # politique appliquée
    employee_ref = models.BigIntegerField()
    work_date = models.DateField()
    first_in = models.DateTimeField(null=True, blank=True)
    last_out = models.DateTimeField(null=True, blank=True)
    worked_seconds = models.PositiveIntegerField(default=0)
    intervals = models.JSONField(default=list)
    event_count = models.PositiveIntegerField(default=0)
    is_complete = models.BooleanField(default=False)
    has_anomaly = models.BooleanField(default=False)
    algorithm_version = models.CharField(max_length=20)
    computed_at = models.DateTimeField()

    class Meta:
        db_table = "attendance_daily"
        constraints = [models.UniqueConstraint(fields=["company", "employee_ref", "work_date"], name="uq_daily_employee_date")]
        indexes = [models.Index(fields=["company", "work_date"], name="ix_daily_date")]
