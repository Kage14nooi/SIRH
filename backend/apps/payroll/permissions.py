"""Codes de permission de la paie. Séparation des tâches : préparer, approuver et payer sont TROIS permissions
distinctes, et le service interdit en plus qu'une même personne enchaîne les étapes sur un même run."""
PERIOD_MANAGE = "payroll.period.manage"
RUN_READ = "payroll.run.read"
RUN_PREPARE = "payroll.run.prepare"
RUN_APPROVE = "payroll.run.approve"
RUN_PAY = "payroll.run.pay"
RUN_CLOSE = "payroll.run.close"
PAYSLIP_READ = "payroll.payslip.read"
CALCULATION_READ = "payroll.calculation.read"  # trace détaillée : montants et paramètres sensibles
RULESET_READ = "payroll.ruleset.read"

CATALOG = [
    (PERIOD_MANAGE, "Gérer les périodes de paie"),
    (RUN_READ, "Consulter les exécutions de paie"),
    (RUN_PREPARE, "Préparer et calculer une paie"),
    (RUN_APPROVE, "Approuver ou rejeter une paie"),
    (RUN_PAY, "Exécuter le paiement d'une paie"),
    (RUN_CLOSE, "Clôturer une paie"),
    (PAYSLIP_READ, "Consulter les bulletins de paie"),
    (CALCULATION_READ, "Consulter le détail des calculs de paie"),
    (RULESET_READ, "Consulter les jeux de règles de paie"),
]

# Sensibles : exigent la 2FA quand la politique est active (accounts.api_permissions). La lecture des jeux de règles
# (métadonnées publiques) ne l'est pas.
SENSITIVE = (PERIOD_MANAGE, RUN_PREPARE, RUN_APPROVE, RUN_PAY, RUN_CLOSE, PAYSLIP_READ, CALCULATION_READ)
