"""Jetons à usage unique (invitation, réinitialisation) et e-mails associés.

Le jeton brut n'est jamais stocké ni renvoyé par l'API : il part uniquement par e-mail.
"""
import hashlib
import secrets
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.mail import send_mail
from django.db import transaction
from django.utils import timezone
from rest_framework.exceptions import ValidationError

from apps.core import events
from apps.core.exceptions import DomainError

from .models import Membership, User, UserToken


class InvalidToken(DomainError):
    status_code = 400
    default_code = "token.invalid"
    default_detail = "Lien invalide ou expiré."


def _hash(raw: str) -> str:
    return hashlib.sha256(raw.encode()).hexdigest()


def issue_token(user: User, purpose: str) -> str:
    """Crée un jeton et invalide les précédents non utilisés du même type."""
    UserToken.objects.filter(user=user, purpose=purpose, used_at__isnull=True).update(used_at=timezone.now())
    raw = secrets.token_urlsafe(32)
    UserToken.objects.create(
        user=user,
        purpose=purpose,
        token_hash=_hash(raw),
        expires_at=timezone.now() + timedelta(hours=settings.TOKEN_TTL_HOURS[purpose]),
    )
    return raw


def _consume(raw: str, purpose: str) -> User:
    """Marque le jeton utilisé (verrou) et retourne l'utilisateur ; lève InvalidToken sinon."""
    token = (
        UserToken.objects.select_for_update()
        .select_related("user")
        .filter(token_hash=_hash(raw or ""), purpose=purpose, used_at__isnull=True)
        .first()
    )
    if token is None or token.expires_at <= timezone.now():
        raise InvalidToken()
    token.used_at = timezone.now()
    token.save(update_fields=["used_at"])
    return token.user


def _check_password_policy(password: str, user: User) -> None:
    try:
        validate_password(password, user)
    except DjangoValidationError as exc:
        raise ValidationError({"password": list(exc.messages)}) from exc


def _link(path: str, raw: str) -> str:
    # Fragment (#) et non query (?) : le navigateur ne l'envoie jamais au serveur, donc le jeton
    # n'apparaît ni dans les journaux Nginx, ni dans l'en-tête Referer.
    return f"{settings.FRONTEND_URL}{path}#token={raw}"


def send_invitation_email(user: User, company_name: str, raw: str) -> None:
    send_mail(
        f"Invitation à rejoindre {company_name}",
        f"Vous avez été invité à rejoindre « {company_name} » sur le SIRH.\n\n"
        f"Définissez votre mot de passe (lien valable {settings.TOKEN_TTL_HOURS['invite']} h) :\n"
        f"{_link('/activate', raw)}\n",
        settings.DEFAULT_FROM_EMAIL,
        [user.email],
    )


def send_added_email(user: User, company_name: str) -> None:
    send_mail(
        f"Accès ajouté : {company_name}",
        f"Vous avez maintenant accès à « {company_name} » sur le SIRH.\n",
        settings.DEFAULT_FROM_EMAIL,
        [user.email],
    )


def request_password_reset(email: str) -> None:
    """Silencieux si le compte n'existe pas ou n'est pas actif : la réponse API est identique."""
    user = User.objects.filter(email=(email or "").strip().lower(), status="active").first()
    if user is None:
        return
    raw = issue_token(user, "reset")
    events.publish("auth.password_reset_requested", aggregate_type="user", aggregate_id=user.id, company_id=None)
    send_mail(
        "Réinitialisation de votre mot de passe",
        f"Pour choisir un nouveau mot de passe (lien valable {settings.TOKEN_TTL_HOURS['reset']} h) :\n"
        f"{_link('/reset-password', raw)}\n\nSi vous n'êtes pas à l'origine de cette demande, ignorez ce message.",
        settings.DEFAULT_FROM_EMAIL,
        [user.email],
    )


@transaction.atomic
def confirm_password_reset(raw: str, password: str) -> None:
    user = _consume(raw, "reset")
    _check_password_policy(password, user)
    user.set_password(password)  # change le hash de session : les sessions ouvertes sont invalidées
    user.failed_login_count = 0
    user.locked_until = None
    user.save(update_fields=["password", "failed_login_count", "locked_until", "updated_at"])
    events.publish("auth.password_reset", aggregate_type="user", aggregate_id=user.id, company_id=None)


@transaction.atomic
def activate_account(raw: str, password: str) -> None:
    user = _consume(raw, "invite")
    _check_password_policy(password, user)
    user.set_password(password)
    user.status = "active"
    user.save(update_fields=["password", "status", "updated_at"])
    Membership.unscoped.filter(user=user, status="invited").update(status="active")
    events.publish("auth.account_activated", aggregate_type="user", aggregate_id=user.id, company_id=None)
