"""Intégrité du pointage garantie PAR LA BASE (triggers MySQL) : même un UPDATE SQL direct est refusé.
Ne s'exécute que sur MySQL (`DJANGO_SETTINGS_MODULE=config.settings.test_mysql`) ; SQLite est ignoré."""
import pytest
from django.db import DatabaseError, connection, transaction

from apps.attendance import corrections
from apps.attendance.models import AttendanceCorrection, AttendanceEvent, RawPunch

from .conftest import body_of, ev, iso

pytestmark = pytest.mark.skipif(connection.vendor != "mysql", reason="triggers MySQL uniquement")


def sql(statement, params=()):
    with connection.cursor() as cursor, transaction.atomic():
        cursor.execute(statement, params)


@pytest.fixture
def stored(att, terminal, clock):
    terminal.post(body_of(ev(ts=iso(h=5), direction="in", user="99")))  # identifiant non associé : employee_ref NULL
    with att.T():
        return AttendanceEvent.objects.get(), RawPunch.objects.get()


def test_raw_journal_cannot_be_updated_by_direct_sql(stored):
    _, raw = stored
    with pytest.raises(DatabaseError, match="ajout seul"):
        sql("UPDATE attendance_raw_punch SET status = 'rejected' WHERE id = %s", [raw.id])


def test_event_facts_cannot_be_updated_by_direct_sql_but_the_controlled_transitions_can(stored):
    event, _ = stored
    for column, value in (("occurred_at", "2020-01-01 00:00:00.000000"), ("direction", "out"), ("verification_method", "pin"), ("dedup_key", "x" * 64)):
        with pytest.raises(DatabaseError, match="immuable"):
            sql(f"UPDATE attendance_event SET {column} = %s WHERE id = %s", [value, event.id])
    sql("UPDATE attendance_event SET employee_ref = 7 WHERE id = %s", [event.id])        # NULL -> valeur : permis
    with pytest.raises(DatabaseError, match="immuable"):
        sql("UPDATE attendance_event SET employee_ref = 8 WHERE id = %s", [event.id])  # valeur -> autre : refusé


def test_a_decided_correction_is_frozen_by_the_database(att, stored):
    with att.T():
        c = corrections.request_correction(actor=att.admin, kind="add_event", employee_ref=1, establishment=att.establishment,
                                           occurred_at=__import__("datetime").datetime(2026, 3, 2, 14, tzinfo=__import__("datetime").timezone.utc),
                                           direction="out", reason="r")
        corrections.decide(actor=att.approver, correction=c, approve=True)
    with pytest.raises(DatabaseError, match="figee"):
        sql("UPDATE attendance_correction SET reason = 'réécrit' WHERE id = %s", [c.id])
