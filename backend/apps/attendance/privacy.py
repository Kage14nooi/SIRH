"""Confidentialité : politique par établissement et consentements. AUCUNE donnée biométrique ici : des références
(base légale, analyse d'impact, justificatif) et des indicateurs. La conformité juridique par pays n'est PAS décidée par
le code : l'entreprise la documente et la référence ; le code refuse seulement d'agir sans ces références.
Voir docs/biometric-privacy.md."""
from __future__ import annotations

from django.db import IntegrityError, transaction
from django.db.models import Q
from django.utils import timezone

from apps.core import events
from apps.core.exceptions import DomainError

from .models import BIOMETRIC, AttendancePolicy, BiometricConsent

POLICY_FIELDS = (
    "workday_cutoff", "min_gap_seconds", "max_shift_hours", "late_event_hours", "silent_after_minutes",
    "clock_skew_tolerance_seconds", "future_tolerance_seconds", "infer_direction", "biometric_allowed",
    "biometric_methods", "biometric_legal_basis_ref", "biometric_assessment_ref", "biometric_consent_required",
    "on_privacy_violation", "retention_days",
)


def get_policy(establishment) -> AttendancePolicy:
    """Politique de l'établissement ; créée avec les valeurs par défaut (techniques, biométrie désactivée) au besoin."""
    return AttendancePolicy.objects.get_or_create(establishment=establishment)[0]


@transaction.atomic
def update_policy(*, actor, establishment, **fields) -> AttendancePolicy:
    unknown = set(fields) - set(POLICY_FIELDS)
    if unknown:
        raise DomainError(f"Champs inconnus : {sorted(unknown)}", code="attendance.invalid_field")
    policy = get_policy(establishment)
    before = {k: getattr(policy, k) for k in fields}
    for key, value in fields.items():
        setattr(policy, key, value)
    methods = policy.biometric_methods or []
    if not isinstance(methods, list) or set(methods) - set(BIOMETRIC):
        raise DomainError("biometric_methods : liste de moyens biométriques connus.", code="attendance.invalid_methods")
    if policy.biometric_allowed:
        if not policy.biometric_legal_basis_ref.strip() or not policy.biometric_assessment_ref.strip():
            raise DomainError(
                "Activer la biométrie exige de référencer la base légale ET l'analyse d'impact (aucune activation sans trace).",
                code="attendance.biometric_needs_references",
            )
        if not methods:
            raise DomainError("Indiquer au moins un moyen biométrique autorisé.", code="attendance.invalid_methods")
    if policy.retention_days is not None and policy.retention_days < 1:
        raise DomainError("retention_days doit être >= 1 (ou vide : aucune purge automatique).", code="attendance.invalid_retention")
    try:
        with transaction.atomic():
            policy.save()
    except IntegrityError as exc:
        raise DomainError("Politique invalide.", code="attendance.invalid_policy") from exc
    events.publish("attendance.policy.updated", aggregate_type="attendance_policy", aggregate_id=policy.id,
                   changes={k: [str(before[k]), str(getattr(policy, k))] for k in fields if before[k] != getattr(policy, k)})
    return policy


def has_active_consent(employee_ref: int, method: str, at) -> bool:
    return BiometricConsent.objects.filter(employee_ref=employee_ref, method=method, granted_at__lte=at).filter(
        Q(withdrawn_at__isnull=True) | Q(withdrawn_at__gt=at)).exists()


def check_method(policy: AttendancePolicy, method: str, employee_ref: int | None, occurred_at) -> list[str]:
    """Violations de la politique pour ce moyen de vérification (liste vide = conforme)."""
    if method not in BIOMETRIC:
        return []
    if not policy.biometric_allowed:
        return ["biometric_not_allowed"]
    if method not in (policy.biometric_methods or []):
        return ["biometric_method_not_allowed"]
    if policy.biometric_consent_required and employee_ref is not None and not has_active_consent(employee_ref, method, occurred_at):
        return ["biometric_consent_missing"]
    return []


@transaction.atomic
def record_consent(*, actor, employee_ref: int, method: str, evidence_ref: str, granted_at=None) -> BiometricConsent:
    if method not in BIOMETRIC:
        raise DomainError("Moyen biométrique inconnu.", code="attendance.invalid_methods")
    if not evidence_ref.strip():
        raise DomainError("Un justificatif (référence du document signé) est requis.", code="attendance.evidence_required")
    granted_at = granted_at or timezone.now()
    if has_active_consent(employee_ref, method, timezone.now()):
        raise DomainError("Un consentement actif existe déjà pour ce moyen.", code="attendance.consent_exists")
    consent = BiometricConsent.objects.create(employee_ref=employee_ref, method=method, granted_at=granted_at,
                                              evidence_ref=evidence_ref.strip()[:255], recorded_by=actor)
    events.publish("attendance.consent.recorded", aggregate_type="attendance_consent", aggregate_id=consent.id,
                   changes={"method": method})
    return consent


@transaction.atomic
def withdraw_consent(*, actor, consent: BiometricConsent) -> BiometricConsent:
    """Le retrait vaut pour l'AVENIR : les pointages antérieurs restent valides (le retrait n'est pas rétroactif),
    et le terminal doit cesser d'utiliser ce moyen pour ce salarié (action côté exploitation)."""
    if consent.withdrawn_at:
        raise DomainError("Consentement déjà retiré.", code="attendance.already_withdrawn")
    consent.withdrawn_at = timezone.now()
    consent.save()
    events.publish("attendance.consent.withdrawn", aggregate_type="attendance_consent", aggregate_id=consent.id,
                   changes={"method": consent.method})
    return consent
