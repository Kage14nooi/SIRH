"""Permissions des contrats. La rémunération et l'approbation sont sensibles (2FA quand la politique l'impose)."""
TYPE_READ = "contracts.type.read"
TYPE_MANAGE = "contracts.type.manage"
CONTRACT_READ = "contracts.contract.read"
CONTRACT_MANAGE = "contracts.contract.manage"
CONTRACT_APPROVE = "contracts.contract.approve"
SALARY_READ = "contracts.salary.read"
SALARY_MANAGE = "contracts.salary.manage"

CATALOG = [
    (TYPE_READ, "Consulter les types de contrat"),
    (TYPE_MANAGE, "Gérer le catalogue des types de contrat"),
    (CONTRACT_READ, "Consulter les contrats (selon le périmètre)"),
    (CONTRACT_MANAGE, "Créer et modifier les brouillons, suspendre, reprendre, rompre"),
    (CONTRACT_APPROVE, "Approuver (activer) un contrat : personne différente du créateur"),
    (SALARY_READ, "Consulter la rémunération"),
    (SALARY_MANAGE, "Fixer et modifier la rémunération (avenants)"),
]
SENSITIVE = (CONTRACT_APPROVE, SALARY_READ, SALARY_MANAGE)
