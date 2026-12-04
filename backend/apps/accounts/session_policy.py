"""Politique de session : durée absolue, suivi des sessions actives, révocation.

- Durée ABSOLUE : SESSION_SAVE_EVERY_REQUEST rend la session glissante ; sans plafond, une session volée active
  vivrait indéfiniment. Passé SESSION_ABSOLUTE_SECONDS depuis la connexion, elle est détruite.
- Sessions actives : chaque connexion est enregistrée (clé chiffrée) pour pouvoir lister et révoquer.
"""
import hashlib
import time
from importlib import import_module

from django.conf import settings
from django.contrib.auth import logout
from django.utils import timezone

from apps.core import crypto
from apps.core.request_context import get_request_info

from .models import UserSession

LOGIN_AT_KEY = "login_at"
SEEN_AT_KEY = "seen_at"
TOUCH_EVERY_SECONDS = 300


def _store(key: str | None = None):
    return import_module(settings.SESSION_ENGINE).SessionStore(key)


def _hash(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def register_session(request, user) -> None:
    """À appeler juste APRÈS `login()` (qui renouvelle la clé de session)."""
    key = request.session.session_key
    if not key:
        request.session.save()
        key = request.session.session_key
    UserSession.objects.create(
        user=user, session_hash=_hash(key), session_key_enc=crypto.encrypt(key),
        ip_address=get_request_info().ip_address, user_agent=request.META.get("HTTP_USER_AGENT", "")[:200],
    )


def forget_current(request) -> None:
    key = request.session.session_key
    if key:
        UserSession.objects.filter(session_hash=_hash(key)).delete()


def current_hash(request) -> str | None:
    key = request.session.session_key
    return _hash(key) if key else None


def list_active(user) -> list[UserSession]:
    """Sessions encore vivantes (les expirées sont purgées au passage)."""
    alive = []
    for s in UserSession.objects.filter(user=user).order_by("-created_at"):
        key = crypto.decrypt(s.session_key_enc)
        if _store().exists(key):
            alive.append(s)
        else:
            s.delete()
    return alive


def revoke(session: UserSession) -> None:
    _store(crypto.decrypt(session.session_key_enc)).delete()
    session.delete()


def revoke_all(user, *, except_hash: str | None = None) -> int:
    count = 0
    for s in UserSession.objects.filter(user=user):
        if s.session_hash != except_hash:
            revoke(s)
            count += 1
    return count


class AbsoluteSessionMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.user.is_authenticated:
            now = time.time()
            started = request.session.get(LOGIN_AT_KEY)
            if started is None:
                request.session[LOGIN_AT_KEY] = now
            elif now - started > settings.SESSION_ABSOLUTE_SECONDS:
                forget_current(request)
                logout(request)
                return self.get_response(request)
            # « Dernière activité » : au plus une écriture toutes les 5 minutes (pas une par requête).
            if now - request.session.get(SEEN_AT_KEY, 0) > TOUCH_EVERY_SECONDS:
                request.session[SEEN_AT_KEY] = now
                key = request.session.session_key
                if key:
                    UserSession.objects.filter(session_hash=_hash(key)).update(last_seen_at=timezone.now())
        return self.get_response(request)


def rebind_current(request, old_hash: str | None) -> str | None:
    """`update_session_auth_hash` renouvelle la CLÉ de la session courante : on rattache la ligne suivie à la nouvelle
    clé (sinon elle serait prise pour une « autre » session et révoquée). Retourne le nouveau hash."""
    key = request.session.session_key
    if not key:
        return None
    new_hash = _hash(key)
    if old_hash:
        UserSession.objects.filter(session_hash=old_hash).update(session_hash=new_hash, session_key_enc=crypto.encrypt(key))
    return new_hash
