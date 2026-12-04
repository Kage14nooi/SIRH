"""Catalogue des permissions (module.ressource.action) et rôles système.

Chaque app déclare ses codes dans son propre `permissions.py` ; ce module les consolide.
Ajouter un module = ajouter son CATALOG ici.
"""
from apps.payroll import permissions as payroll_perms
from apps.tenants import permissions as tenants_perms

ROLES_READ = "accounts.role.read"
MEMBERSHIPS_READ = "accounts.membership.read"
MEMBERSHIPS_MANAGE = "accounts.membership.manage"
ROLES_MANAGE = "accounts.role.manage"
AUDIT_READ = "audit.log.read"

CATALOG = [
    *tenants_perms.CATALOG,
    *payroll_perms.CATALOG,  # constantes seulement : aucun import de modèle (pas de cycle)
    (ROLES_READ, "Consulter les rôles"),
    (MEMBERSHIPS_READ, "Consulter les accès utilisateurs"),
    (MEMBERSHIPS_MANAGE, "Inviter, suspendre, révoquer des accès"),
    (ROLES_MANAGE, "Créer et modifier les rôles"),
    (AUDIT_READ, "Consulter le journal d'audit"),
]

ALL_CODES = [code for code, _ in CATALOG]

# Rôles livrés par défaut, copiés dans chaque entreprise (non supprimables).
SYSTEM_ROLES = {
    "Administrateur": ALL_CODES,
    "Employé": [],  # accès self-service uniquement (phase 2+)
}
ADMIN_ROLE = "Administrateur"
