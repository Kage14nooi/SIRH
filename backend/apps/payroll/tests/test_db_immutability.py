"""Immuabilité garantie PAR LA BASE (triggers MySQL) : même un UPDATE/DELETE SQL direct est refusé.
Ces tests ne s'exécutent que sur MySQL (`DJANGO_SETTINGS_MODULE=config.settings.test_mysql`) ; SQLite est ignoré."""
import pytest
from django.db import DatabaseError, connection, transaction
from django.utils import timezone

from apps.audit.models import AuditLog
from apps.core.tenant_context import tenant_context
from apps.payroll.models import PayrollCalculation, PayrollPayment

pytestmark = pytest.mark.skipif(connection.vendor != "mysql", reason="triggers MySQL uniquement")


def sql(statement, params=()):
    with connection.cursor() as cursor, transaction.atomic():
        cursor.execute(statement, params)


def test_audit_log_is_append_only_for_any_sql_user(db):
    entry = AuditLog.objects.create(occurred_at=timezone.now(), action="a.b", object_type="x", object_id=1)
    with pytest.raises(DatabaseError, match="append-only"):
        sql("UPDATE audit_log SET action = 'falsifie' WHERE id = %s", [entry.id])
    with pytest.raises(DatabaseError, match="append-only"):
        sql("DELETE FROM audit_log WHERE id = %s", [entry.id])
    assert AuditLog.objects.get(pk=entry.pk).action == "a.b"


def test_calculation_history_and_payment_are_append_only(pay):
    run = pay.paid(pay.period(1))
    with tenant_context(pay.company.id):
        calc = PayrollCalculation.objects.filter(run=run).first()
        payment = PayrollPayment.objects.get(run=run)
    with pytest.raises(DatabaseError, match="ajout seul"):
        sql("UPDATE payroll_calculation SET has_errors = 1 WHERE id = %s", [calc.id])
    with pytest.raises(DatabaseError, match="ajout seul"):
        sql("DELETE FROM payroll_calculation WHERE id = %s", [calc.id])
    with pytest.raises(DatabaseError, match="ajout seul"):
        sql("UPDATE payroll_payment SET amount = 1 WHERE id = %s", [payment.id])


def test_payslips_lines_and_snapshots_are_frozen_once_the_run_is_approved(pay):
    period = pay.period(1)
    in_review = pay.in_review(period)
    # Avant approbation : modifiable (le calcul remplace les bulletins d'un run non verrouillé).
    sql("UPDATE payslip SET net_amount = net_amount WHERE run_id = %s", [in_review.id])
    from apps.payroll import services
    with tenant_context(pay.company.id):
        approved = services.approve_run(actor=pay.approver, run=in_review)
    for statement in (
        "UPDATE payslip SET net_amount = 1 WHERE run_id = %s",
        "DELETE FROM payslip WHERE run_id = %s",
        "UPDATE payroll_input_snapshot SET checksum = 'x' WHERE run_id = %s",
        "DELETE FROM payroll_input_snapshot WHERE run_id = %s",
        "UPDATE payslip_line SET amount = 1 WHERE payslip_id IN (SELECT id FROM payslip WHERE run_id = %s)",
        "DELETE FROM payslip_line WHERE payslip_id IN (SELECT id FROM payslip WHERE run_id = %s)",
    ):
        with pytest.raises(DatabaseError, match="verrouillee"):
            sql(statement, [approved.id])
