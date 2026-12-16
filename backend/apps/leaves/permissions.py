"""Permissions des congés. Poser une demande est un droit « pour soi » : le service lie la demande au dossier de l'utilisateur."""
TYPE_READ = "leaves.type.read"
TYPE_MANAGE = "leaves.type.manage"
REQUEST_CREATE = "leaves.request.create"
REQUEST_READ = "leaves.request.read"
BALANCE_READ = "leaves.balance.read"
BALANCE_MANAGE = "leaves.balance.manage"

CATALOG = [
    (TYPE_READ, "Consulter les types de congé"),
    (TYPE_MANAGE, "Gérer le catalogue des types de congé"),
    (REQUEST_CREATE, "Poser et annuler ses propres demandes de congé"),
    (REQUEST_READ, "Consulter les demandes de congé (selon le périmètre)"),
    (BALANCE_READ, "Consulter les soldes de congé (selon le périmètre)"),
    (BALANCE_MANAGE, "Créditer ou corriger un solde de congé"),
]
SENSITIVE = (BALANCE_MANAGE,)
