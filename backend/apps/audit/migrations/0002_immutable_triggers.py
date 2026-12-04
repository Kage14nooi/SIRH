"""Immuabilité de l'audit AU NIVEAU DE LA BASE : aucun UPDATE ni DELETE sur audit_log, quel que soit l'utilisateur SQL
(y compris celui de l'application). Sans cela, l'immuabilité ne tenait qu'au code Python (contournable par un accès SQL).
MySQL seulement (SQLite des tests : la garde ORM suffit, voir apps/core/tests/test_db_immutability.py pour MySQL)."""
from django.db import migrations

TRIGGERS = {
    "audit_log_no_update": "BEFORE UPDATE",
    "audit_log_no_delete": "BEFORE DELETE",
}


def create(apps, schema_editor):
    if schema_editor.connection.vendor != "mysql":
        return
    for name, when in TRIGGERS.items():
        schema_editor.execute(
            f"CREATE TRIGGER {name} {when} ON audit_log FOR EACH ROW "
            "SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'audit_log est en ajout seul (append-only)'"
        )


def drop(apps, schema_editor):
    if schema_editor.connection.vendor != "mysql":
        return
    for name in TRIGGERS:
        schema_editor.execute(f"DROP TRIGGER IF EXISTS {name}")


class Migration(migrations.Migration):
    atomic = False  # MySQL : le DDL (CREATE TRIGGER) valide implicitement et ne peut pas être annulé
    dependencies = [("audit", "0001_initial")]
    operations = [migrations.RunPython(create, drop)]
