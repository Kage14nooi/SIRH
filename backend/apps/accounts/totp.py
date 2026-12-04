"""TOTP (RFC 6238, SHA-1, 6 chiffres, pas de 30 s) en bibliothèque standard, sans dépendance."""
import base64
import hmac
import os
import struct
import time
from urllib.parse import quote

PERIOD = 30
DIGITS = 6


def generate_secret() -> str:
    return base64.b32encode(os.urandom(20)).decode().rstrip("=")


def _key(secret: str) -> bytes:
    return base64.b32decode(secret + "=" * (-len(secret) % 8))


def code_at(secret: str, step: int, digits: int = DIGITS) -> str:
    digest = hmac.new(_key(secret), struct.pack(">Q", step), "sha1").digest()
    offset = digest[-1] & 0x0F
    value = (struct.unpack(">I", digest[offset : offset + 4])[0] & 0x7FFFFFFF) % (10**digits)
    return str(value).zfill(digits)


def current_step(now: float | None = None) -> int:
    return int((time.time() if now is None else now) // PERIOD)


def verify(secret: str, code: str, *, last_step: int = 0, now: float | None = None, window: int = 1) -> int | None:
    """Retourne le pas validé, ou None. Tolère ±`window` pas d'horloge ; un pas déjà utilisé
    (<= last_step) est refusé : un code ne sert qu'une fois (anti-rejeu)."""
    if not (code and code.isdigit() and len(code) == DIGITS):
        return None
    step = current_step(now)
    matched = None
    for candidate in range(step - window, step + window + 1):  # sans court-circuit : temps constant
        if hmac.compare_digest(code_at(secret, candidate), code) and candidate > last_step:
            matched = candidate
    return matched


def provisioning_uri(secret: str, account: str, issuer: str = "SIRH") -> str:
    label = quote(f"{issuer}:{account}")
    return f"otpauth://totp/{label}?secret={secret}&issuer={quote(issuer)}&digits={DIGITS}&period={PERIOD}"
