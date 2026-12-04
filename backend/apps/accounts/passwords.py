"""Politique et changement de mot de passe."""
from django.conf import settings
from django.contrib.auth.hashers import check_password
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from django.core.mail import send_mail
from django.db import transaction
from rest_framework.exceptions import ValidationError

from apps.core import events
from apps.core.exceptions import AccountLocked, DomainError

from . import session_policy
from .models import User
from .services import register_failure


def check_password_policy(password: str, user: User) -> None:
    try:
        validate_password(password, user)
    except DjangoValidationError as exc:
        raise ValidationError({"password": list(exc.messages)}) from exc


def change_password(request, user: User, *, current_password: str, new_password: str) -> int:
    """Changement par l'utilisateur CONNECTÉ : exige le mot de passe actuel (une session volée ne suffit pas).
    Les échecs comptent pour le verrouillage. Toutes les AUTRES sessions sont révoquées ; la courante est conservée.
    Retourne le nombre de sessions révoquées."""
    from django.utils import timezone

    if user.locked_until and user.locked_until > timezone.now():
        raise AccountLocked()
    if not check_password(current_password or "", user.password):
        register_failure(user)
        raise DomainError("Mot de passe actuel incorrect.", code="auth.current_password_invalid")
    if current_password == new_password:
        raise DomainError("Le nouveau mot de passe doit être différent de l'actuel.", code="auth.password_unchanged")
    check_password_policy(new_password, user)
    with transaction.atomic():
        user.set_password(new_password)
        user.save(update_fields=["password", "updated_at"])
        events.publish("auth.password_changed", aggregate_type="user", aggregate_id=user.id, company_id=None)
        transaction.on_commit(lambda: send_mail(
            "Votre mot de passe a été modifié",
            "Le mot de passe de votre compte SIRH vient d'être modifié. Si ce n'est pas vous, réinitialisez-le "
            "immédiatement et contactez votre administrateur.",
            settings.DEFAULT_FROM_EMAIL, [user.email],
        ))
    from django.contrib.auth import update_session_auth_hash

    old_hash = session_policy.current_hash(request)
    update_session_auth_hash(request, user)  # la session courante reste valide… mais change de CLÉ
    new_hash = session_policy.rebind_current(request, old_hash)
    return session_policy.revoke_all(user, except_hash=new_hash)
