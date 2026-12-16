"""Permissions du module employés. Les données d'identité et bancaires ont leurs propres droits (sensibles : 2FA)."""
EMPLOYEE_READ = "employees.employee.read"
EMPLOYEE_MANAGE = "employees.employee.manage"
SENSITIVE_READ = "employees.sensitive.read"
SENSITIVE_MANAGE = "employees.sensitive.manage"

CATALOG = [
    (EMPLOYEE_READ, "Consulter les dossiers employés (selon le périmètre)"),
    (EMPLOYEE_MANAGE, "Créer, modifier, embaucher, suspendre, faire sortir, affecter"),
    (SENSITIVE_READ, "Consulter les données sensibles (valeurs masquées)"),
    (SENSITIVE_MANAGE, "Saisir les données sensibles (identité, coordonnées bancaires)"),
]
SENSITIVE = (SENSITIVE_READ, SENSITIVE_MANAGE)
