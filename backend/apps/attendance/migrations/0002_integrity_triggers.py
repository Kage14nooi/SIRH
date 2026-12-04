"""Intégrité du pointage AU NIVEAU DE LA BASE (MySQL) : un pointage est un FAIT, éventuellement une preuve.
- journal brut : jamais modifié ;
- événement : seuls `employee_ref` (NULL -> valeur) et `voided_correction_id` (NULL -> valeur) peuvent changer ;
- correction : figée dès qu'elle est décidée.
Pas de trigger DELETE : la purge de rétention (attendance.retention) doit pouvoir supprimer.
SQLite (tests) : les gardes ORM suffisent."""
from django.db import migrations

STATEMENTS = {
    "attendance_raw_no_update": (
        "CREATE TRIGGER attendance_raw_no_update BEFORE UPDATE ON attendance_raw_punch FOR EACH ROW "
        "SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'journal brut en ajout seul'"
    ),
    "attendance_event_facts": (
        "CREATE TRIGGER attendance_event_facts BEFORE UPDATE ON attendance_event FOR EACH ROW BEGIN "
        "IF NOT (OLD.establishment_id <=> NEW.establishment_id AND OLD.device_id <=> NEW.device_id AND OLD.raw_id <=> NEW.raw_id "
        "AND OLD.terminal_user_id <=> NEW.terminal_user_id AND OLD.occurred_at <=> NEW.occurred_at "
        "AND OLD.received_at <=> NEW.received_at AND OLD.clock_skew_seconds <=> NEW.clock_skew_seconds "
        "AND OLD.direction <=> NEW.direction AND OLD.verification_method <=> NEW.verification_method "
        "AND OLD.source <=> NEW.source AND OLD.dedup_key <=> NEW.dedup_key AND OLD.flags <=> NEW.flags "
        "AND (OLD.employee_ref IS NULL OR OLD.employee_ref <=> NEW.employee_ref) "
        "AND (OLD.voided_correction_id IS NULL OR OLD.voided_correction_id <=> NEW.voided_correction_id)) THEN "
        "SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'pointage immuable'; END IF; END"
    ),
    "attendance_correction_frozen": (
        "CREATE TRIGGER attendance_correction_frozen BEFORE UPDATE ON attendance_correction FOR EACH ROW BEGIN "
        "IF OLD.status <> 'pending' THEN SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'correction decidee figee'; END IF; END"
    ),
}


def create(apps, schema_editor):
    if schema_editor.connection.vendor == "mysql":
        for sql in STATEMENTS.values():
            schema_editor.execute(sql)


def drop(apps, schema_editor):
    if schema_editor.connection.vendor == "mysql":
        for name in STATEMENTS:
            schema_editor.execute(f"DROP TRIGGER IF EXISTS {name}")


class Migration(migrations.Migration):
    atomic = False  # MySQL : le DDL (CREATE TRIGGER) valide implicitement et ne peut pas être annulé
    dependencies = [("attendance", "0001_initial")]
    operations = [migrations.RunPython(create, drop)]
