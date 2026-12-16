"""Permissions du moteur de workflows. Décider une tâche exige `task.act` ET d'être l'approbateur désigné (contrôlé en service)."""
DEFINITION_READ = "workflows.definition.read"
DEFINITION_MANAGE = "workflows.definition.manage"
INSTANCE_READ = "workflows.instance.read"
TASK_ACT = "workflows.task.act"

CATALOG = [
    (DEFINITION_READ, "Consulter les définitions de workflow"),
    (DEFINITION_MANAGE, "Créer une nouvelle version d'une définition de workflow"),
    (INSTANCE_READ, "Consulter toutes les demandes en cours (sinon : les siennes et celles à traiter)"),
    (TASK_ACT, "Consulter et décider les tâches qui me sont assignées"),
]
SENSITIVE = (DEFINITION_MANAGE,)
