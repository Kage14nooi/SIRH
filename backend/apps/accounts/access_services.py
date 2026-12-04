"""Gestion des accès de l'entreprise active : invitations, accès, rôles.

Garde-fous : on ne peut accorder que des permissions que l'on détient (pas d'élévation de
privilèges), on ne modifie pas son propre accès (pas de verrouillage accidentel), les rôles
système sont immuables.
"""
from django.db import transaction

from apps.core import events
from apps.core.exceptions import DomainError
from apps.core.tenant_context import require_tenant_id

from . import permissions as perms
from . import selectors, tokens
from .models import AccessRole, Membership, Permission, RolePermission, User


class Forbidden(DomainError):
    status_code = 403
    default_code = "access.forbidden"
    default_detail = "Opération non autorisée."


def _role_codes(role: AccessRole) -> set[str]:
    return set(RolePermission.objects.filter(role=role).values_list("permission__code", flat=True))


def _assert_can_grant(actor: User, codes: set[str]) -> None:
    missing = codes - selectors.effective_permission_codes(actor, require_tenant_id())
    if missing:
        raise Forbidden(
            "Vous ne pouvez pas accorder des permissions que vous ne détenez pas.",
            code="access.escalation",
        )


def _assert_outranks(actor: User, role: AccessRole) -> None:
    """Hiérarchie : on ne modifie (statut, rôle) que des accès dont le rôle ne dépasse pas nos
    propres permissions. Sans cela, un gestionnaire d'accès de bas niveau pourrait suspendre ou
    rétrograder un administrateur (contrôle d'accès au niveau fonction cassé)."""
    if _role_codes(role) - selectors.effective_permission_codes(actor, require_tenant_id()):
        raise Forbidden(
            "Vous ne pouvez pas modifier un accès plus privilégié que le vôtre.", code="access.hierarchy"
        )


@transaction.atomic
def invite_member(*, actor: User, email: str, role: AccessRole, scope_type="company", establishment=None) -> Membership:
    company_id = require_tenant_id()
    _assert_can_grant(actor, _role_codes(role))
    email = email.strip().lower()
    user, created = User.objects.get_or_create(email=email, defaults={"status": "invited"})
    if Membership.objects.filter(
        user=user, role=role, scope_type=scope_type, establishment=establishment
    ).exclude(status="revoked").exists():
        raise DomainError("Cet utilisateur a déjà cet accès.", code="membership.exists")
    # Utilisateur déjà actif : accès immédiat (notifié par e-mail). Sinon : invitation à activer.
    status = "invited" if user.status == "invited" else "active"
    membership = Membership.objects.create(
        user=user, role=role, scope_type=scope_type, establishment=establishment, status=status
    )
    events.publish(
        "membership.invited", aggregate_type="membership", aggregate_id=membership.id,
        changes={"role": role.name, "scope_type": scope_type, "status": status},
    )
    from apps.tenants.selectors import get_current_company

    company_name = get_current_company().name
    raw = tokens.issue_token(user, "invite") if status == "invited" else None
    transaction.on_commit(
        lambda: tokens.send_invitation_email(user, company_name, raw)
        if raw
        else tokens.send_added_email(user, company_name)
    )
    return membership


ALLOWED_TRANSITIONS = {
    "active": {"suspended", "revoked"},
    "suspended": {"active", "revoked"},
    "invited": {"revoked"},
    "revoked": set(),
}


@transaction.atomic
def update_membership(*, actor: User, membership: Membership, status=None, role: AccessRole | None = None) -> Membership:
    if membership.user_id == actor.id:
        raise Forbidden("Vous ne pouvez pas modifier votre propre accès.", code="access.self")
    _assert_outranks(actor, membership.role)
    changes = {}
    if status is not None and status != membership.status:
        if status not in ALLOWED_TRANSITIONS[membership.status]:
            raise DomainError("Transition de statut impossible.", code="membership.bad_transition")
        changes["status"] = [membership.status, status]
        membership.status = status
    if role is not None and role.id != membership.role_id:
        _assert_can_grant(actor, _role_codes(role))
        changes["role"] = [membership.role.name, role.name]
        membership.role = role
    if changes:
        membership.save()
        events.publish("membership.updated", aggregate_type="membership", aggregate_id=membership.id, changes=changes)
        selectors.clear_permission_cache()
    return membership


def _resolve_codes(codes: list[str]) -> list[Permission]:
    found = {p.code: p for p in Permission.objects.filter(code__in=codes)}
    unknown = sorted(set(codes) - set(found))
    if unknown:
        raise DomainError(f"Permissions inconnues : {', '.join(unknown)}", code="role.unknown_permission")
    return list(found.values())


@transaction.atomic
def create_role(*, actor: User, name: str, permission_codes: list[str]) -> AccessRole:
    require_tenant_id()
    resolved = _resolve_codes(permission_codes)  # valide l'existence avant le contrôle d'escalade
    _assert_can_grant(actor, set(permission_codes))
    if AccessRole.objects.filter(name=name).exists():
        raise DomainError("Ce nom de rôle existe déjà.", code="role.name_taken")
    role = AccessRole.objects.create(name=name, is_system=False)
    for permission in resolved:
        RolePermission.objects.create(role=role, permission=permission)
    events.publish("role.created", aggregate_type="role", aggregate_id=role.id,
                   changes={"name": name, "permissions": sorted(permission_codes)})
    return role


@transaction.atomic
def update_role(*, actor: User, role: AccessRole, name: str | None, permission_codes: list[str] | None) -> AccessRole:
    if role.is_system:
        raise Forbidden("Un rôle système ne peut pas être modifié.", code="role.system")
    _assert_outranks(actor, role)
    changes = {}
    if name is not None and name != role.name:
        if AccessRole.objects.filter(name=name).exclude(id=role.id).exists():
            raise DomainError("Ce nom de rôle existe déjà.", code="role.name_taken")
        changes["name"] = [role.name, name]
        role.name = name
        role.save()
    if permission_codes is not None:
        new, old = set(permission_codes), _role_codes(role)
        added = _resolve_codes(sorted(new - old))
        # Seules les permissions AJOUTÉES sont soumises à la règle d'escalade.
        _assert_can_grant(actor, new - old)
        RolePermission.objects.filter(role=role).exclude(permission__code__in=new).delete()
        for permission in added:
            RolePermission.objects.create(role=role, permission=permission)
        changes["permissions"] = {"added": sorted(new - old), "removed": sorted(old - new)}
    if changes:
        events.publish("role.updated", aggregate_type="role", aggregate_id=role.id, changes=changes)
        selectors.clear_permission_cache()
    return role


@transaction.atomic
def delete_role(*, actor: User, role: AccessRole) -> None:
    if role.is_system:
        raise Forbidden("Un rôle système ne peut pas être supprimé.", code="role.system")
    _assert_outranks(actor, role)
    if Membership.objects.filter(role=role).exists():
        raise DomainError("Ce rôle est encore attribué.", code="role.in_use")
    role_id, name = role.id, role.name
    RolePermission.objects.filter(role=role).delete()
    role.delete()
    events.publish("role.deleted", aggregate_type="role", aggregate_id=role_id, changes={"name": name})
    selectors.clear_permission_cache()
