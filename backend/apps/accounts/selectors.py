"""Lectures accounts. Les accès à Membership/RolePermission utilisent `unscoped` avec un
company_id EXPLICITE : c'est le point où le tenant est résolu, donc avant tout contexte."""
import uuid

from apps.core.request_context import permission_cache
from apps.tenants.models import Company

from .models import AccessRole, Membership, RolePermission


def get_user_company(user, company_public_id):
    """Retourne la Company si `user` y a un accès actif, sinon None (→ 403)."""
    try:
        public_id = uuid.UUID(str(company_public_id))
    except ValueError:
        return None
    return (
        Company.objects.filter(
            public_id=public_id,
            status="active",
            id__in=Membership.unscoped.filter(user=user, status="active").values("company_id"),
        )
        .first()
    )


def list_user_companies(user):
    return Company.objects.filter(
        status="active",
        id__in=Membership.unscoped.filter(user=user, status="active").values("company_id"),
    ).order_by("name")


def effective_permission_codes(user, company_id) -> frozenset[str]:
    """Permissions valables sur TOUTE l'entreprise : union des rôles des accès ACTIFS de périmètre
    `company`. Un accès limité (self, subordinates, establishment, department) ne donne PAS de droit
    à l'échelle de l'entreprise : ses droits passent par `membership_scopes` (selectors métier).
    Sans cette restriction, un rôle donné « à soi-même » agirait sur toute l'entreprise."""
    if not user.is_active:
        return frozenset()
    cache = permission_cache.get()
    key = (user.id, company_id)
    if cache is not None and key in cache:
        return cache[key]
    role_ids = Membership.unscoped.filter(
        company_id=company_id, user=user, status="active", scope_type="company"
    ).values("role_id")
    codes = frozenset(
        RolePermission.unscoped.filter(company_id=company_id, role_id__in=role_ids)
        .values_list("permission__code", flat=True)
    )
    if cache is not None:
        cache[key] = codes
    return codes


def clear_permission_cache() -> None:
    """À appeler après toute modification d'accès ou de rôle au sein d'une requête (le cache est par requête)."""
    cache = permission_cache.get()
    if cache is not None:
        cache.clear()


def membership_scopes(user, company_id, permission_code):
    """Périmètres (scope_type, establishment_id, department_id) donnant `permission_code`.
    Consommé par les selectors des modules métier pour filtrer dans le SQL (phase 2+)."""
    memberships = Membership.unscoped.filter(
        company_id=company_id,
        user=user,
        status="active",
        role__role_permissions__permission__code=permission_code,
    )
    return list(memberships.values_list("scope_type", "establishment_id", "department_id").distinct())


def list_roles():
    """Rôles du tenant courant (TenantManager) avec leurs permissions, sans N+1."""
    return AccessRole.objects.prefetch_related("role_permissions__permission").order_by("name")


def list_memberships():
    return Membership.objects.select_related("user", "role").order_by("id")
