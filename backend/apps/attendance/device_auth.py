"""Authentification d'une pointeuse qui POUSSE ses événements : requête signée par un secret propre à chaque équipement.

    X-Device-Id  : identifiant public de l'équipement
    X-Timestamp  : secondes epoch (fenêtre de ±ATTENDANCE_AUTH_WINDOW_SECONDS)
    X-Nonce      : identifiant de requête, 8 à 64 caractères, à usage unique
    X-Signature  : hex(HMAC-SHA256(secret, f"{timestamp}.{nonce}." + corps))

Propriétés : (1) aucun jeton partageable entre équipements ; (2) le corps est signé, donc non altérable en transit ;
(3) fenêtre + nonce = pas de rejeu ; (4) toute défaillance renvoie la MÊME réponse (aucune indication sur ce qui a
échoué : équipement inconnu, désactivé, signature fausse, horloge) ; (5) le secret n'est stocké que chiffré.
"""
from __future__ import annotations

import hashlib
import hmac
import re
import time
import uuid

from django.conf import settings
from django.core.cache import cache
from django.utils import timezone

from apps.core import crypto

from .models import Device

NONCE_RE = re.compile(r"^[A-Za-z0-9_-]{8,64}$")
_DUMMY_SECRET = b"\x00" * 32  # égalise le temps de calcul quand l'équipement n'existe pas


class DeviceAuthFailed(Exception):
    """Authentification refusée (cause volontairement non précisée)."""


class DeviceRateLimited(Exception):
    pass


def sign(secret: str, timestamp: int | str, nonce: str, body: bytes) -> str:
    """Signature attendue (utilisée aussi par les tests et par le script de simulation de terminal)."""
    return hmac.new(secret.encode(), f"{timestamp}.{nonce}.".encode() + body, hashlib.sha256).hexdigest()


def _candidate_secrets(device: Device, now) -> list[str]:
    secrets_ = [crypto.decrypt(device.secret_enc)] if device.secret_enc else []
    if device.previous_secret_enc and device.previous_secret_expires_at and device.previous_secret_expires_at > now:
        secrets_.append(crypto.decrypt(device.previous_secret_enc))  # rotation : l'ancien reste valable jusqu'à expiration
    return secrets_


def authenticate(*, device_id: str, timestamp: str, nonce: str, signature: str, body: bytes, now=None) -> Device:
    now = now or timezone.now()
    try:
        device = Device.unscoped.get(public_id=uuid.UUID(str(device_id)))
    except (Device.DoesNotExist, ValueError, TypeError):
        device = None

    candidates = _candidate_secrets(device, now) if device and device.status == "active" else []
    try:
        ts = int(timestamp)
    except (TypeError, ValueError):
        ts = None
    if not (isinstance(signature, str) and signature.isascii()):
        signature = ""  # compare_digest refuse le non-ASCII : on traite comme une signature fausse, sans exception
    shape_ok = ts is not None and bool(NONCE_RE.match(nonce or "")) and isinstance(signature, str) and len(signature) == 64

    # Calcul de signature TOUJOURS effectué (même équipement inconnu) : pas de différence de temps exploitable.
    ok = False
    for secret in candidates or [_DUMMY_SECRET.hex()]:
        expected = sign(secret, ts if ts is not None else 0, nonce if shape_ok else "x", body)
        ok = hmac.compare_digest(expected, (signature or "").lower()) or ok
    fresh = shape_ok and abs(now.timestamp() - ts) <= settings.ATTENDANCE_AUTH_WINDOW_SECONDS

    if not (device and candidates and shape_ok and fresh and ok):
        raise DeviceAuthFailed()

    # Rejeu : le nonce n'est consommé QU'APRÈS une signature valide (un tiers ne peut pas « brûler » le nonce d'un autre).
    if not cache.add(f"devnonce:{device.id}:{nonce}", 1, timeout=settings.ATTENDANCE_NONCE_TTL_SECONDS):
        raise DeviceAuthFailed()

    # Limitation par terminal, après authentification (un inconnu ne peut pas épuiser le quota d'un équipement légitime).
    minute_key = f"devrate:{device.id}:{int(time.time() // 60)}"
    cache.add(minute_key, 0, timeout=120)
    if cache.incr(minute_key) > settings.ATTENDANCE_DEVICE_RATE_PER_MINUTE:
        raise DeviceRateLimited()
    return device
