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
