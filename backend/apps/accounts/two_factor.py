"""2FA TOTP : activation, vérification (code ou code de secours), désactivation."""
import secrets

from django.contrib.auth.hashers import check_password
from django.db import transaction
from django.utils import timezone
from django.utils.crypto import salted_hmac

from apps.core import crypto, events
from apps.core.exceptions import AccountLocked, DomainError

from . import totp
from .models import User, UserRecoveryCode
from .services import register_failure

RECOVERY_CODE_COUNT = 8


class TwoFactorInvalid(DomainError):
    status_code = 401
    default_code = "auth.2fa_invalid"
    default_detail = "Code de vérification invalide."


def _hash(code: str) -> str:
    """HMAC-SHA256 avec clé serveur (dérivée de SECRET_KEY) : un dump de la base seul ne permet pas
    de tester des codes hors ligne. Les codes font 80 bits (voir `new_recovery_code`)."""
    return salted_hmac("sirh.recovery-code", code.strip().lower(), algorithm="sha256").hexdigest()


def new_recovery_code() -> str:
    return f"{secrets.token_hex(5)}-{secrets.token_hex(5)}"


def claim_totp_step(user: User, step: int) -> bool:
    """Réserve le pas TOTP de façon ATOMIQUE (UPDATE conditionnel). Deux requêtes simultanées avec le
    même code : une seule gagne, l'autre échoue (anti-rejeu même sous concurrence)."""
    claimed = User.objects.filter(pk=user.pk, totp_last_step__lt=step).update(totp_last_step=step)
    if claimed:
        user.totp_last_step = step
    return bool(claimed)


def begin_setup(user: User) -> tuple[str, str]:
    """Génère un secret (chiffré en base) ; la 2FA n'est active qu'après `confirm_setup`."""
    if user.totp_enabled:
        raise DomainError("La double authentification est déjà activée.", code="auth.2fa_already_enabled")
    secret = totp.generate_secret()
    user.totp_secret_enc = crypto.encrypt(secret)
    user.save(update_fields=["totp_secret_enc", "updated_at"])
    return secret, totp.provisioning_uri(secret, user.email)


def _consume_recovery_code(user: User, code: str, now) -> bool:
    with transaction.atomic():  # verrou : un code de secours ne peut servir qu'une fois
        recovery = (
            UserRecoveryCode.objects.select_for_update()
            .filter(user=user, code_hash=_hash(code), used_at__isnull=True)
            .first()
        )
        if recovery is None:
            return False
        recovery.used_at = now
        recovery.save(update_fields=["used_at"])
        events.publish("auth.2fa_recovery_used", aggregate_type="user", aggregate_id=user.id, company_id=None)
        return True


@transaction.atomic
def confirm_setup(user: User, code: str) -> list[str]:
    """Valide le premier code, active la 2FA et retourne les codes de secours (affichés UNE fois)."""
    if user.totp_enabled or not user.totp_secret_enc:
        raise DomainError("Aucune activation en cours.", code="auth.2fa_no_setup")
    step = totp.verify(crypto.decrypt(user.totp_secret_enc), code, last_step=user.totp_last_step)
    if step is None:
        raise TwoFactorInvalid()
    if not claim_totp_step(user, step):
        raise TwoFactorInvalid()
    user.totp_enabled = True
    user.save(update_fields=["totp_enabled", "updated_at"])
    UserRecoveryCode.objects.filter(user=user).delete()
    codes = [new_recovery_code() for _ in range(RECOVERY_CODE_COUNT)]
    UserRecoveryCode.objects.bulk_create([UserRecoveryCode(user=user, code_hash=_hash(c)) for c in codes])
    events.publish("auth.2fa_enabled", aggregate_type="user", aggregate_id=user.id, company_id=None)
    return codes


def verify_second_factor(user: User, code: str) -> None:
    """Code TOTP à usage unique, ou code de secours à usage unique. Les échecs comptent pour le
    verrouillage du compte (même compteur que le mot de passe)."""
    now = timezone.now()
    if user.locked_until and user.locked_until > now:
        raise AccountLocked()
    code = (code or "").strip()
    if user.totp_enabled and user.totp_secret_enc:
        step = totp.verify(crypto.decrypt(user.totp_secret_enc), code, last_step=user.totp_last_step)
        if step is not None and claim_totp_step(user, step):
            return
    if _consume_recovery_code(user, code, now):
        return
    register_failure(user, now)
    raise TwoFactorInvalid()


def disable(user: User, *, password: str, code: str) -> None:
    """Désactivation : exige mot de passe ET code (une session volée ne suffit pas)."""
    if not user.totp_enabled:
        raise DomainError("La double authentification n'est pas activée.", code="auth.2fa_not_enabled")
    if not check_password(password or "", user.password):
        raise DomainError("Mot de passe incorrect.", code="auth.invalid_credentials")
    verify_second_factor(user, code)
    user.totp_enabled = False
    user.totp_secret_enc = None
    user.totp_last_step = 0
    user.save(update_fields=["totp_enabled", "totp_secret_enc", "totp_last_step", "updated_at"])
    UserRecoveryCode.objects.filter(user=user).delete()
    events.publish("auth.2fa_disabled", aggregate_type="user", aggregate_id=user.id, company_id=None)
