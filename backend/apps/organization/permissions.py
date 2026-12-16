"""Permissions du module organisation (départements, postes). Aucune n'est sensible : ce sont des référentiels."""
DEPARTMENT_READ = "organization.department.read"
DEPARTMENT_MANAGE = "organization.department.manage"
POSITION_READ = "organization.position.read"
POSITION_MANAGE = "organization.position.manage"

CATALOG = [
    (DEPARTMENT_READ, "Consulter les départements"),
    (DEPARTMENT_MANAGE, "Créer, modifier, déplacer, désactiver les départements"),
    (POSITION_READ, "Consulter les postes"),
    (POSITION_MANAGE, "Créer, modifier, désactiver les postes"),
]
