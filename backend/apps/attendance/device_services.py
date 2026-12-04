"""Gestion des équipements : enregistrement, association à un établissement, secrets, correspondance des identifiants."""
from __future__ import annotations

import secrets
from datetime import timedelta

from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from apps.core import crypto, events
from apps.core.exceptions import DomainError
from apps.core.tenant_context import require_tenant_id

from .connectors import registry
from .connectors.ssrf import TargetNotAllowed, validate_target_url
from .engine.timezones import InvalidTimestamp, zone
from .models import Device, DeviceUserMapping


def new_secret() -> str:
    return secrets.token_urlsafe(32)


def _validate(vendor: str, model: str, transport: str, timezone_name: str, config: dict) -> None:
    if vendor not in {c.vendor for c in registry.available()}:
        raise DomainError(f"Fabricant inconnu : {vendor}.", code="attendance.unknown_vendor")
    connector = registry.get(vendor)
    if not registry.supports(vendor, model):
        raise DomainError("Ce modèle n'est pas supporté par ce connecteur.", code="attendance.unsupported_model")
    if (transport == "push" and not connector.supports_push) or (transport == "pull" and not connector.supports_pull):
        raise DomainError(f"Le connecteur {vendor} ne supporte pas le mode {transport}.", code="attendance.unsupported_transport")
    problems = connector.validate_config(config)
    if problems:
        raise DomainError("; ".join(problems), code="attendance.invalid_config")
    if timezone_name:
        try:
            zone(timezone_name)
        except InvalidTimestamp as exc:
            raise DomainError(str(exc), code="attendance.invalid_timezone") from exc
    if transport == "pull":
        try:
            validate_target_url(config["base_url"], settings.ATTENDANCE_PULL_ALLOWED_CIDRS)
        except TargetNotAllowed as exc:  # échec dès l'enregistrement : pas d'équipement impossible à interroger
            raise DomainError(str(exc), code="attendance.target_not_allowed") from exc


@transaction.atomic
def register_device(*, actor, establishment, name: str, vendor: str, model: str = "", serial_number: str,
                    transport: str = "push", timezone_name: str = "", config: dict | None = None,
                    pull_credential: str | None = None) -> tuple[Device, str]:
    """Crée l'équipement (statut « pending ») et retourne (équipement, SECRET EN CLAIR). Le secret n'est montré qu'ici."""
    require_tenant_id()
    config = config or {}
    _validate(vendor, model, transport, timezone_name, config)
    secret = new_secret()
    device = Device(
        establishment=establishment, name=name, vendor=vendor, model=model, serial_number=serial_number,
        transport=transport, timezone=timezone_name, config=config, secret_enc=crypto.encrypt(secret), created_by=actor,
        pull_credential_enc=crypto.encrypt(pull_credential) if pull_credential else None,
    )
    try:
        with transaction.atomic():
            device.save()
    except IntegrityError as exc:
        raise DomainError("Ce numéro de série est déjà enregistré.", code="attendance.serial_taken") from exc
    events.publish("attendance.device.registered", aggregate_type="device", aggregate_id=device.id,
                   changes={"vendor": vendor, "model": model, "transport": transport, "establishment": establishment.id})
    return device, secret


@transaction.atomic
def set_status(*, actor, device: Device, status: str) -> Device:
    allowed = {"active": {"pending", "disabled"}, "disabled": {"active", "pending"}, "retired": {"pending", "active", "disabled"}}
    if device.status not in allowed.get(status, set()):
        raise DomainError(f"Transition impossible : {device.status} → {status}.", code="attendance.invalid_transition")
    old = device.status
    device.status = status
    if status == "retired":  # un équipement retiré ne peut plus jamais s'authentifier
        device.secret_enc, device.previous_secret_enc, device.previous_secret_expires_at = b"", None, None
    device.save()
    events.publish(f"attendance.device.{status}", aggregate_type="device", aggregate_id=device.id, changes={"from": old})
    return device


@transaction.atomic
def rotate_secret(*, actor, device: Device) -> str:
    """Nouveau secret ; l'ancien reste valable `ATTENDANCE_SECRET_GRACE_HOURS` pour laisser le temps de reconfigurer."""
    if device.status == "retired":
        raise DomainError("Équipement retiré.", code="attendance.invalid_transition")
    secret = new_secret()
    device.previous_secret_enc = device.secret_enc
    device.previous_secret_expires_at = timezone.now() + timedelta(hours=settings.ATTENDANCE_SECRET_GRACE_HOURS)
    device.secret_enc = crypto.encrypt(secret)
    device.secret_version += 1
    device.save()
    events.publish("attendance.device.secret_rotated", aggregate_type="device", aggregate_id=device.id,
                   changes={"secret_version": device.secret_version})
    return secret


@transaction.atomic
def update_device(*, actor, device: Device, **fields) -> Device:
    allowed = {"name", "timezone_name", "config", "firmware_version", "pull_credential"}
    unknown = set(fields) - allowed
    if unknown:
        raise DomainError(f"Champs non modifiables : {sorted(unknown)}", code="attendance.invalid_field")
    config = fields.get("config", device.config)
    tz = fields.get("timezone_name", device.timezone)
    _validate(device.vendor, device.model, device.transport, tz, config)
    device.name = fields.get("name", device.name)
    device.timezone, device.config = tz, config
    device.firmware_version = fields.get("firmware_version", device.firmware_version)
    if fields.get("pull_credential"):
        device.pull_credential_enc = crypto.encrypt(fields["pull_credential"])
    device.save()
    events.publish("attendance.device.updated", aggregate_type="device", aggregate_id=device.id,
                   changes={"fields": sorted(k for k in fields if k != "pull_credential")})  # jamais la valeur du secret
    return device


@transaction.atomic
def map_user(*, actor, device: Device, terminal_user_id: str, employee_ref: int) -> DeviceUserMapping:
    """Associe un identifiant du terminal à un salarié, puis rattache les pointages déjà reçus et restés orphelins."""
    from . import ingestion

    if DeviceUserMapping.objects.filter(device=device, terminal_user_id=terminal_user_id).exists():
        raise DomainError("Cet identifiant est déjà associé : supprimez l'association avant d'en créer une autre.",
                          code="attendance.mapping_exists")
    mapping = DeviceUserMapping.objects.create(device=device, terminal_user_id=terminal_user_id, employee_ref=employee_ref, created_by=actor)
    events.publish("attendance.mapping.created", aggregate_type="device", aggregate_id=device.id,
                   changes={"employee_ref": employee_ref})
    ingestion.bind_orphan_events(device, terminal_user_id, employee_ref)
    return mapping


@transaction.atomic
def unmap_user(*, actor, mapping: DeviceUserMapping) -> None:
    events.publish("attendance.mapping.deleted", aggregate_type="device", aggregate_id=mapping.device_id,
                   changes={"employee_ref": mapping.employee_ref})
    mapping.delete()
