"""Chiffrement symétrique des champs sensibles (Fernet : AES-128-CBC + HMAC).

Clé globale provisoire (settings.FIELD_ENCRYPTION_KEY) : politique par tenant / rotation à décider.
"""
from cryptography.fernet import Fernet
from django.conf import settings


def _fernet() -> Fernet:
    return Fernet(settings.FIELD_ENCRYPTION_KEY.encode())


def encrypt(plain: str) -> bytes:
    return _fernet().encrypt(plain.encode())


def decrypt(token: bytes) -> str:
    return _fernet().decrypt(bytes(token)).decode()


def blind_index(plain: str) -> str:
    """Empreinte déterministe (HMAC-SHA256) pour rechercher et dédoublonner une valeur chiffrée sans la déchiffrer.
    Clé dérivée de la clé de chiffrement avec un contexte distinct : la rotation de l'une impose celle de l'autre."""
    import hashlib
    import hmac

    key = hashlib.sha256(b"sirh/blind-index/v1:" + settings.FIELD_ENCRYPTION_KEY.encode()).digest()
    normalized = "".join(plain.split()).upper()
    return hmac.new(key, normalized.encode(), hashlib.sha256).hexdigest()
