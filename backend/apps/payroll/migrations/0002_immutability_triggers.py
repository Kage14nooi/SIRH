"""Immuabilité de la paie AU NIVEAU DE LA BASE (MySQL) : l'historique de calcul et le paiement sont en ajout seul ;
bulletins, lignes et instantanés ne bougent plus dès que l'exécution est approuvée, payée ou clôturée. Même un accès SQL
direct est refusé. (SQLite des tests : les gardes ORM suffisent.)"""
from django.db import migrations

LOCKED = "('approved','paid','closed')"
APPEND_ONLY = {"payroll_calculation": "calc", "payroll_payment": "payment"}
# table -> (alias, sous-requête donnant le statut du run, colonne à lire dans OLD/NEW)
LOCKED_BY_RUN = {
    "payslip": ("payslip", "SELECT status FROM payroll_run WHERE id = {row}.run_id"),
    "payroll_input_snapshot": ("snapshot", "SELECT status FROM payroll_run WHERE id = {row}.run_id"),
    "payslip_line": ("line", "SELECT r.status FROM payslip p JOIN payroll_run r ON r.id = p.run_id WHERE p.id = {row}.payslip_id"),
}


def _statements():
    for table, alias in APPEND_ONLY.items():
        for event in ("UPDATE", "DELETE"):
            yield f"{alias}_no_{event.lower()}", (
                f"CREATE TRIGGER {alias}_no_{event.lower()} BEFORE {event} ON {table} FOR EACH ROW "
                f"SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '{table} est en ajout seul'"
            )
    for table, (alias, query) in LOCKED_BY_RUN.items():
        for event, row in (("INSERT", "NEW"), ("UPDATE", "OLD"), ("DELETE", "OLD")):
            name = f"{alias}_locked_{event.lower()}"
            yield name, (
                f"CREATE TRIGGER {name} BEFORE {event} ON {table} FOR EACH ROW BEGIN "
                f"IF ({query.format(row=row)}) IN {LOCKED} THEN "
                f"SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'execution de paie verrouillee : utiliser une regularisation'; "
                "END IF; END"
            )


def create(apps, schema_editor):
    if schema_editor.connection.vendor != "mysql":
        return
    for _name, sql in _statements():
        schema_editor.execute(sql)


def drop(apps, schema_editor):
    if schema_editor.connection.vendor != "mysql":
        return
    for name, _sql in _statements():
        schema_editor.execute(f"DROP TRIGGER IF EXISTS {name}")


class Migration(migrations.Migration):
    atomic = False  # MySQL : le DDL (CREATE TRIGGER) valide implicitement et ne peut pas être annulé
    dependencies = [("payroll", "0001_initial")]
    operations = [migrations.RunPython(create, drop)]
