"""Écritures accounts : authentification, verrouillage, amorçage d'une entreprise."""
import functools
import hashlib
import logging
from datetime import timedelta

from django.conf import settings
from django.contrib.auth.hashers import check_password, make_password
from django.core.cache import cache
from django.db import transaction
from django.db.models import F
from django.utils import timezone

from apps.core import events, permission_registry
from apps.core.exceptions import AccountLocked, InvalidCredentials
from apps.core.tenant_context import tenant_context
from apps.tenants import services as tenants_services

from . import permissions as perms
from .models import AccessRole, Membership, Permission, RolePermission, User


security_log = logging.getLogger("apps.security")


@functools.cache
def _dummy_hash() -> str:
    return make_password("dummy-password-for-timing")


def _unknown_key(email: str) -> str:
    return "login_fail:" + hashlib.sha256(email.encode()).hexdigest()[:32]


def _unknown_account_attempt(email: str, password: str) -> None:
    """Email inconnu : on applique le MÊME verrouillage qu'à un compte réel (compteur en cache,
    clé = hash de l'email). Sans cela, « 5 échecs puis 403 » révélerait quels comptes existent."""
    key = _unknown_key(email)
    if cache.get(key, 0) >= settings.LOGIN_MAX_FAILURES:
        raise AccountLocked()
    check_password(password or "", _dummy_hash())  # temps de calcul équilibré
    cache.add(key, 0, timeout=settings.LOGIN_LOCK_MINUTES * 60)
    cache.incr(key)  # atomique (Redis)
    security_log.info("login_failed_unknown_account ref=%s", key[-8:])
    raise InvalidCredentials()


def verify_password(*, email: str, password: str) -> User:
    """Étape 1 : email + mot de passe. Message identique pour tous les échecs (pas d'énumération) ;
    temps de calcul et verrouillage équilibrés pour un email inconnu. Ne connecte pas : voir `complete_login`."""
    email = (email or "").strip().lower()
    user = User.objects.filter(email=email).first()
    if user is None:
        _unknown_account_attempt(email, password)

    now = timezone.now()
    if user.locked_until and user.locked_until > now:
        raise AccountLocked()
    if user.status in ("disabled", "locked") or not check_password(password or "", user.password):
        register_failure(user, now)
        raise InvalidCredentials()
    if user.status != "active":  # invité : pas encore de mot de passe activé
        raise InvalidCredentials()
    return user


def complete_login(user: User) -> User:
    """Dernière étape (après mot de passe, et 2FA si activée) : remise à zéro et audit."""
    user.failed_login_count = 0
    user.locked_until = None
    user.last_login = timezone.now()
    user.save(update_fields=["failed_login_count", "locked_until", "last_login", "updated_at"])
    events.publish("auth.login_succeeded", aggregate_type="user", aggregate_id=user.id, company_id=None)
    return user


@transaction.atomic
def register_failure(user: User, now=None) -> None:
    """Incrément ATOMIQUE en base (UPDATE ... SET n = n + 1). Un « lire, ajouter 1, écrire » perdrait
    des échecs sous requêtes parallèles : un attaquant pourrait tester bien plus que N mots de passe."""
    now = now or timezone.now()
    User.objects.filter(pk=user.pk).update(failed_login_count=F("failed_login_count") + 1, updated_at=now)
    user.refresh_from_db(fields=["failed_login_count"])
    event = "auth.login_failed"
    if user.failed_login_count >= settings.LOGIN_MAX_FAILURES:
        locked_until = now + timedelta(minutes=settings.LOGIN_LOCK_MINUTES)
        User.objects.filter(pk=user.pk).update(locked_until=locked_until)
        user.locked_until = locked_until
        event = "auth.account_locked"
    events.publish(event, aggregate_type="user", aggregate_id=user.id, company_id=None)


def sync_permission_catalog() -> None:
    """Aligne la table `permission` sur le catalogue du code (idempotent)."""
    for code, description in permission_registry.catalog():
        Permission.objects.update_or_create(
            code=code, defaults={"module": code.split(".")[0], "description": description}
        )


@transaction.atomic
def provision_system_roles(company) -> dict[str, AccessRole]:
    """Copie les rôles système dans l'entreprise (doit être appelé dans son tenant_context).
    Idempotent : rejoué après ajout de permissions au catalogue, il complète les rôles existants."""
    sync_permission_catalog()
    by_code = {p.code: p for p in Permission.objects.all()}
    roles = {}
    for name, codes in perms.system_roles().items():
        role, _ = AccessRole.objects.get_or_create(company=company, name=name, defaults={"is_system": True})
        for code in codes:
            RolePermission.objects.get_or_create(company=company, role=role, permission=by_code[code])
        roles[name] = role
    return roles


@transaction.atomic
def onboard_company(*, owner: User, **company_data):
    """Crée l'entreprise, ses rôles système et rattache `owner` comme administrateur (périmètre company)."""
    company = tenants_services.create_company(**company_data)
    with tenant_context(company.id):
        roles = provision_system_roles(company)
        membership = Membership.objects.create(
            company=company, user=owner, role=roles[perms.ADMIN_ROLE], scope_type="company", status="active"
        )
        events.publish(
            "membership.created", aggregate_type="membership", aggregate_id=membership.id,
            changes={"role": perms.ADMIN_ROLE, "scope_type": "company"},
        )
    return company
