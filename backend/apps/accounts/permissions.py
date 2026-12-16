"""Permissions du module accounts et rôles système.

Chaque app déclare son catalogue via `core.permission_registry` (AppConfig.ready) ; le catalogue global et les codes
sensibles s'obtiennent par le registre, jamais en important les modules des autres apps.
"""
from apps.core import permission_registry

ROLES_READ = "accounts.role.read"
MEMBERSHIPS_READ = "accounts.membership.read"
MEMBERSHIPS_MANAGE = "accounts.membership.manage"
ROLES_MANAGE = "accounts.role.manage"

CATALOG = [
    (ROLES_READ, "Consulter les rôles"),
    (MEMBERSHIPS_READ, "Consulter les accès utilisateurs"),
    (MEMBERSHIPS_MANAGE, "Inviter, suspendre, révoquer des accès"),
    (ROLES_MANAGE, "Créer et modifier les rôles"),
]
SENSITIVE = (MEMBERSHIPS_MANAGE, ROLES_MANAGE)

ADMIN_ROLE = "Administrateur"
EMPLOYEE_ROLE = "Employé"


def system_roles() -> dict[str, list[str]]:
    """Rôles livrés par défaut, copiés dans chaque entreprise (non supprimables). Calculé à l'appel : le catalogue
    complet n'est connu qu'une fois toutes les apps prêtes."""
    return {
        ADMIN_ROLE: permission_registry.all_codes(),
        EMPLOYEE_ROLE: permission_registry.employee_codes(),  # self-service : chaque app déclare ses droits « pour soi »
    }
