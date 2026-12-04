"""Synchronisation : interrogation (pull) des terminaux, reprise sur erreur avec retard exponentiel, détection des
terminaux muets. Un terminal en panne ne doit jamais empêcher la synchronisation des autres, ni passer inaperçu."""
from __future__ import annotations

import logging
import urllib.error
import urllib.request
from datetime import timedelta

from django.conf import settings
from django.utils import timezone

from apps.core import crypto
from apps.core.tenant_context import tenant_context

from . import anomalies, ingestion
from .connectors import registry
from .connectors.base import ConnectorError
from .connectors.ssrf import TargetNotAllowed, validate_target_url
from .models import Device
from .privacy import get_policy

logger = logging.getLogger(__name__)
FAILURES_BEFORE_ALERT = 5
MAX_BACKOFF_MINUTES = 60


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):  # une redirection pourrait contourner la garde SSRF
        return None


def default_http(url: str, headers: dict, timeout: float) -> tuple[int, bytes]:
    request = urllib.request.Request(url, headers=headers, method="GET")
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        with opener.open(request, timeout=timeout) as response:  # noqa: S310 (URL validée par la garde SSRF avant l'appel)
            return response.status, response.read(1_000_001)
    except urllib.error.HTTPError as exc:
        return exc.code, b""
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise ConnectorError("terminal injoignable") from exc


def sync_device(device: Device, *, http=None, now=None):
    """Interroge UN terminal. Lève rien : l'échec est enregistré (compteur, retard, anomalie) et retourné via `last_error`."""
    now = now or timezone.now()
    if device.transport != "pull" or device.status != "active":
        return None
    try:
        validate_target_url(device.config.get("base_url", ""), settings.ATTENDANCE_PULL_ALLOWED_CIDRS)
        connector = registry.get(device.vendor)
        credential = crypto.decrypt(device.pull_credential_enc) if device.pull_credential_enc else None
        fetched = connector.fetch(device.config, credential, device.sync_cursor, http or default_http)
        result = ingestion.process_payload(device, fetched.payload, received_at=now)
    except (ConnectorError, TargetNotAllowed, ingestion.PayloadInvalid, ingestion.BiometricPayloadRejected, KeyError) as exc:
        return _record_failure(device, exc, now)
    except Exception as exc:  # noqa: BLE001 - imprévu : compté comme un échec (retard + alerte), jamais « rejoué chaque minute »
        logger.exception("sync_unexpected device=%s", device.public_id)
        return _record_failure(device, exc, now)
    device.sync_cursor, device.last_sync_at = fetched.next_cursor, now
    device.consecutive_failures, device.next_sync_at, device.last_error = 0, None, ""
    device.save(update_fields=["sync_cursor", "last_sync_at", "consecutive_failures", "next_sync_at", "last_error"])
    return result


def _record_failure(device: Device, exc: Exception, now):
    device.consecutive_failures += 1
    device.last_error = type(exc).__name__ + (": " + str(exc)[:200] if not isinstance(exc, ingestion.BiometricPayloadRejected) else "")
    device.next_sync_at = now + timedelta(minutes=min(2 ** device.consecutive_failures, MAX_BACKOFF_MINUTES))
    device.save(update_fields=["consecutive_failures", "last_error", "next_sync_at"])
    if device.consecutive_failures >= FAILURES_BEFORE_ALERT:
        anomalies.raise_anomaly("sync_failed", device=device, work_date=now.date(), key_extra=str(now.date()),
                                details={"failures": device.consecutive_failures})
    logger.warning("sync_failed device=%s failures=%s error=%s", device.public_id, device.consecutive_failures, type(exc).__name__)
    return None


def sync_due_devices(*, http=None, now=None) -> dict:
    """Pour tous les tenants : les terminaux à interroger dont l'échéance est atteinte. Isolation des échecs par terminal."""
    now = now or timezone.now()
    synced = failed = 0
    due = Device.unscoped.filter(transport="pull", status="active").exclude(next_sync_at__gt=now)
    for device in list(due):
        with tenant_context(device.company_id):
            try:
                outcome = sync_device(Device.objects.get(pk=device.pk), http=http, now=now)
            except Exception:  # noqa: BLE001 - un terminal ne doit jamais bloquer les autres
                logger.exception("sync_unexpected device=%s", device.public_id)
                failed += 1
                continue
        synced += outcome is not None
        failed += outcome is None
    return {"synced": synced, "failed": failed}


def detect_silent_devices(*, now=None) -> int:
    """Terminal actif en mode push resté sans nouvelle plus longtemps que `silent_after_minutes` → anomalie (1 par jour)."""
    now = now or timezone.now()
    raised = 0
    for device in list(Device.unscoped.filter(status="active", transport="push")):
        with tenant_context(device.company_id):
            device = Device.objects.select_related("establishment").get(pk=device.pk)
            policy = get_policy(device.establishment)
            reference = device.last_seen_at or device.created_at
            if now - reference > timedelta(minutes=policy.silent_after_minutes):
                _, created = anomalies.raise_anomaly("device_silent", device=device, work_date=now.date(), key_extra=str(now.date()),
                                                     details={"minutes": int((now - reference).total_seconds() // 60)})
                raised += created
    return raised
