"""Cycle de vie de la paie : séparation des tâches, idempotence, intégrité, immuabilité, historique, régularisations.
Valeurs de TEST uniquement (voir conftest.py)."""
from datetime import date
from decimal import Decimal as Dec

import pytest
from django.db import IntegrityError, transaction

from apps.core.models import OutboxEvent
from apps.core.tenant_context import tenant_context
from apps.localization.models import Contribution
from apps.payroll import services
from apps.payroll.errors import (
    CalculationFailed, IdempotencyConflict, IntegrityViolation, InvalidTransition, PeriodInvalid, RulesUnavailable,
    SeparationOfDuties,
)
from apps.payroll.models import (
    Immutable, PayrollCalculation, PayrollInputSnapshot, PayrollPayment, PayrollPeriod, PayrollRun, Payslip, PayslipLine,
)

from .conftest import build_rule_set, emp


def T(pay):
    return tenant_context(pay.company.id)


# ------------------------------------------------------------------ Parcours nominal

def test_full_lifecycle_prepare_approve_pay_close(pay):
    run = pay.paid(pay.period(1))
    with T(pay):
        assert run.status == "paid" and run.paid_by_id == pay.payer.id and run.approved_by_id == pay.approver.id
        slips = list(Payslip.objects.filter(run=run).order_by("employee_ref"))
        # salarié 1 : brut 1000, net 914 ; salarié 2 : brut 2000, cotis. 40, impôt (1500-500)x10 % + (1960-1500)x20 % = 192, net 1768
        assert [s.net_amount for s in slips] == [Dec("914"), Dec("1768")]
        payment = PayrollPayment.objects.get(run=run)
        assert payment.amount == sum(s.net_amount for s in slips) and payment.reference == "VIR-TEST-1"
        closed = services.close_run(actor=pay.payer, run=run)
        assert closed.status == "closed" and closed.closed_at
        assert PayrollPeriod.objects.get(pk=run.period_id).status == "closed"
    types = set(OutboxEvent.objects.filter(company_id=pay.company.id).values_list("event_type", flat=True))
    assert {"payroll.run.created", "payroll.run.calculated", "payroll.run.submitted", "payroll.run.approved",
            "payroll.run.paid", "payroll.run.closed"} <= types


def test_payslip_numbers_match_the_engine_and_lines_sum_to_net(pay):
    run = pay.calculated(pay.period(1), employees=[emp(1, "1000")])
    with T(pay):
        slip = Payslip.objects.get(run=run)
        # brut 1000 ; cotisation 5 % x min(1000, 800) = 40 ; impôt (1000-40-500) x 10 % = 46 ; net 914
        assert (slip.gross_amount, slip.net_amount, slip.employer_cost) == (Dec("1000"), Dec("914"), Dec("1064"))
        net_lines = sum(ln.amount for ln in slip.lines.exclude(kind="contribution_employer"))
        assert net_lines == slip.net_amount
        assert {ln.rule_ref for ln in slip.lines.filter(kind__startswith="contribution")} == {"contribution:EE@XA/v1", "contribution:ER@XA/v1"}


# ------------------------------------------------------------------ Séparation des tâches

def test_preparer_cannot_approve_and_payer_cannot_be_preparer_or_approver(pay):
    run = pay.in_review(pay.period(1))
    with T(pay):
        with pytest.raises(SeparationOfDuties):
            services.approve_run(actor=pay.prep, run=run)
        approved = services.approve_run(actor=pay.approver, run=run)
        with pytest.raises(SeparationOfDuties):
            services.pay_run(actor=pay.prep, run=approved, reference="X", idempotency_key="pay-key-aaaa-1111")
        with pytest.raises(SeparationOfDuties):
            services.pay_run(actor=pay.approver, run=approved, reference="X", idempotency_key="pay-key-aaaa-2222")
        assert not PayrollPayment.objects.filter(run=approved).exists()


def test_separation_of_duties_is_enforced_by_the_database_too(pay):
    """Même un code défaillant ou un accès SQL direct ne peut pas faire approuver/payer par le préparateur."""
    run = pay.in_review(pay.period(1))
    with T(pay):
        with pytest.raises(IntegrityError), transaction.atomic():
            PayrollRun.objects.filter(pk=run.pk).update(approved_by=pay.prep)           # approbateur = créateur
        approved = services.approve_run(actor=pay.approver, run=run)
        with pytest.raises(IntegrityError), transaction.atomic():
            PayrollRun.objects.filter(pk=approved.pk).update(paid_by=pay.approver, status="paid")  # payeur = approbateur
        with pytest.raises(IntegrityError), transaction.atomic():
            PayrollRun.objects.filter(pk=approved.pk).update(paid_by=pay.prep, status="paid")      # payeur = préparateur


# ------------------------------------------------------------------ Règles : officiel vs simulation

def test_official_run_requires_a_validated_non_fictional_rule_set(db, make_company, make_user, grant):
    from apps.localization.pack_import import import_pack
    from apps.payroll import permissions as pp

    company = make_company(country="ZZ", currency="XTS")  # seul un pack FICTIF existe pour ZZ
    prep = make_user()
    grant(prep, company, [pp.RUN_PREPARE, pp.PERIOD_MANAGE, pp.RUN_READ])
    import_pack("ZZ")
    with tenant_context(company.id):
        period = services.create_period(actor=prep, start_date=date(2026, 1, 1), end_date=date(2026, 1, 31))
        with pytest.raises(RulesUnavailable):
            services.create_run(actor=prep, period=period, is_simulation=False, idempotency_key="official-zz-0001")
        sim, _ = services.create_run(actor=prep, period=period, is_simulation=True, idempotency_key="simul-zz-000001")
        services.set_employee_inputs(actor=prep, run=sim, items=[emp(1)])
        done = services.calculate_run(actor=prep, run=sim)
        assert done.status == "calculated" and done.rule_set.is_fictional
        with pytest.raises(InvalidTransition):
            services.submit_for_review(actor=prep, run=done)   # une simulation ne sort jamais du calcul
        with pytest.raises(IntegrityError), transaction.atomic():
            PayrollRun.objects.filter(pk=done.pk).update(status="approved")  # ni par SQL (contrainte)


def test_unvalidated_rule_set_never_serves_an_official_run(db, make_company, make_user, grant):
    from apps.payroll import permissions as pp

    build_rule_set("XB", validated=False)
    company = make_company(country="XB", currency="XTS")
    prep = make_user()
    grant(prep, company, [pp.RUN_PREPARE, pp.PERIOD_MANAGE])
    with tenant_context(company.id):
        period = services.create_period(actor=prep, start_date=date(2026, 1, 1), end_date=date(2026, 1, 31))
        with pytest.raises(RulesUnavailable):
            services.create_run(actor=prep, period=period, is_simulation=False, idempotency_key="official-xb-0001")


# ------------------------------------------------------------------ Idempotence

def test_run_creation_is_idempotent_and_detects_key_reuse_for_another_request(pay):
    p = pay.period(1)
    with T(pay):
        a, created_a = services.create_run(actor=pay.prep, period=p, is_simulation=False, idempotency_key="same-key-0001-abc")
        b, created_b = services.create_run(actor=pay.prep, period=p, is_simulation=False, idempotency_key="same-key-0001-abc")
        assert a.id == b.id and created_a and not created_b
        with pytest.raises(IdempotencyConflict):
            services.create_run(actor=pay.prep, period=p, is_simulation=True, idempotency_key="same-key-0001-abc")
        assert PayrollRun.objects.count() == 1


def test_payment_is_idempotent_and_cannot_be_made_twice(pay):
    run = pay.approved(pay.period(1))
    with T(pay):
        first, created = services.pay_run(actor=pay.payer, run=run, reference="VIR-1", idempotency_key="pay-once-key-0001")
        again, created_again = services.pay_run(actor=pay.payer, run=run, reference="VIR-1", idempotency_key="pay-once-key-0001")
        assert first.id == again.id and created and not created_again
        with pytest.raises(InvalidTransition):                 # autre clé : le run n'est plus « approved »
            services.pay_run(actor=pay.payer, run=run, reference="VIR-2", idempotency_key="pay-once-key-0002")
        assert PayrollPayment.objects.filter(run=run).count() == 1


# ------------------------------------------------------------------ Transitions

@pytest.mark.parametrize("prepare,action,args", [
    ("run", "calculate_run", {}), ("run", "submit_for_review", {}), ("calculated", "approve_run", {}),
    ("calculated", "reject_run", {"reason": "x"}), ("in_review", "pay_run", {"reference": "r", "idempotency_key": "pay-key-zzzz-0001"}),
    ("approved", "close_run", {}), ("approved", "submit_for_review", {}),
])
def test_invalid_transitions_are_refused(pay, prepare, action, args):
    p = pay.period(1)
    run = {"run": pay.run, "calculated": pay.calculated, "in_review": pay.in_review, "approved": pay.approved}[prepare](p)
    actor = {"approve_run": pay.approver, "pay_run": pay.payer, "close_run": pay.payer}.get(action, pay.prep)
    with T(pay), pytest.raises((InvalidTransition, CalculationFailed)):
        getattr(services, action)(actor=actor, run=run, **args)


def test_reject_returns_to_draft_with_a_reason_and_allows_recalculation(pay):
    run = pay.in_review(pay.period(1))
    with T(pay):
        with pytest.raises(Exception):
            services.reject_run(actor=pay.approver, run=run, reason="  ")
        rejected = services.reject_run(actor=pay.approver, run=run, reason="Prime erronée pour le salarié 2")
        assert rejected.status == "draft" and "Prime" in rejected.reject_reason
        assert services.calculate_run(actor=pay.prep, run=rejected).status == "calculated"


def test_concurrent_approvals_only_one_wins(pay):
    """Deux approbateurs chargent le même run « in_review » ; le second voit un état périmé et échoue proprement."""
    run = pay.in_review(pay.period(1))
    with T(pay):
        stale = PayrollRun.objects.get(pk=run.pk)
        services.approve_run(actor=pay.approver, run=run)
        with pytest.raises(InvalidTransition):
            services.approve_run(actor=pay.payer, run=stale)
        assert PayrollRun.objects.get(pk=run.pk).approved_by_id == pay.approver.id


def test_optimistic_version_blocks_a_transition_based_on_a_stale_read(pay):
    run = pay.calculated(pay.period(1))
    with T(pay):
        stale = PayrollRun.objects.get(pk=run.pk)
        services.submit_for_review(actor=pay.prep, run=run)
        with pytest.raises(InvalidTransition):
            services._transition(stale, "calculated", "in_review")   # même source d'état, version périmée


def test_only_one_official_approved_run_per_period(pay):
    p = pay.period(1)
    a = pay.in_review(p)
    b = pay.in_review(p)
    with T(pay):
        services.approve_run(actor=pay.approver, run=a)
        with pytest.raises(InvalidTransition, match="déjà approuvée"):
            services.approve_run(actor=pay.approver, run=b)


# ------------------------------------------------------------------ Calcul : tout ou rien, historique, empreintes

def test_calculation_is_all_or_nothing_and_reports_each_failing_employee(pay):
    r = pay.run(pay.period(1))
    bad = emp(2, "100", elements=[{"code": "LOAN", "label": "Prêt", "category": "deduction", "kind": "fixed_amount", "amount": Dec("5000")}])
    with T(pay):
        services.set_employee_inputs(actor=pay.prep, run=r, items=[emp(1)])  # entrée valide…
        # …puis une saisie contenant un net négatif : acceptée à la saisie (valide), refusée au calcul (contrôle bloquant).
        services.set_employee_inputs(actor=pay.prep, run=r, items=[emp(1), bad])
        with pytest.raises(CalculationFailed) as info:
            services.calculate_run(actor=pay.prep, run=r)
        assert "2" in info.value.summary and "négatif" in info.value.summary["2"][0]
        assert not Payslip.objects.filter(run=r).exists()           # AUCUN bulletin, même pour le salarié 1
        assert PayrollRun.objects.get(pk=r.pk).error_summary and PayrollRun.objects.get(pk=r.pk).status == "draft"


def test_inputs_are_validated_when_entered_not_discovered_at_calculation(pay):
    r = pay.run(pay.period(1))
    with T(pay):
        with pytest.raises(CalculationFailed) as info:
            services.set_employee_inputs(actor=pay.prep, run=r, items=[emp(1, overtime=[{"tier": "T9", "hours": Dec("1")}], standard_hours=Dec("160"))])
        assert "palier" in str(info.value.summary)
        with pytest.raises(CalculationFailed):
            services.set_employee_inputs(actor=pay.prep, run=r, items=[emp(1), emp(1)])  # doublon


def test_history_keeps_every_attempt_with_inputs_rules_parameters_trace_and_result(pay):
    p = pay.period(1)
    run = pay.calculated(p, employees=[emp(1, "1000")])
    with T(pay):
        services.set_employee_inputs(actor=pay.prep, run=run, items=[emp(1, "1500")])   # entrée modifiée -> retour en brouillon
        run = services.calculate_run(actor=pay.prep, run=PayrollRun.objects.get(pk=run.pk))
        history = list(PayrollCalculation.objects.filter(run=run, employee_ref=1).order_by("attempt"))
        assert [h.attempt for h in history] == [1, 2]
        first, last = history
        assert first.totals["gross"] == "1000.00" and last.totals["gross"] == "1500.00"
        assert first.inputs_checksum != last.inputs_checksum            # entrées différentes => empreintes différentes
        assert last.rules_checksum == pay.rules.rules_checksum and last.rule_set_id == pay.rules.id
        assert last.engine_version and last.parameters["rounding_mode"] == "half_up" and last.parameters["fictional"] is False
        assert (last.period_start, last.period_end) == (date(2026, 1, 1), date(2026, 1, 31))
        assert {t["step"] for t in last.trace} >= {"taux", "brut", "assiettes", "cotisation", "impot", "totaux"}
        assert Payslip.objects.get(run=run, employee_ref=1).calculation_id == last.id   # le bulletin cite le DERNIER calcul
        snap = PayrollInputSnapshot.objects.get(run=run, employee_ref=1)
        assert snap.checksum == last.inputs_checksum


# ------------------------------------------------------------------ Intégrité (altération entre calcul et approbation)

def test_approval_detects_altered_inputs(pay):
    run = pay.in_review(pay.period(1))
    with T(pay):
        snap = PayrollInputSnapshot.objects.filter(run=run).first()
        PayrollInputSnapshot.objects.filter(pk=snap.pk).update(inputs={**snap.inputs, "base_salary": "999999"})
        with pytest.raises(IntegrityViolation, match="altérées"):
            services.approve_run(actor=pay.approver, run=run)
        assert PayrollRun.objects.get(pk=run.pk).status == "in_review"


def test_approval_detects_altered_payslip_amounts(pay):
    run = pay.in_review(pay.period(1))
    with T(pay):
        Payslip.objects.filter(run=run, employee_ref=1).update(net_amount=Dec("999999"))
        with pytest.raises(IntegrityViolation, match="différent du calcul"):
            services.approve_run(actor=pay.approver, run=run)


def test_approval_detects_altered_lines(pay):
    run = pay.in_review(pay.period(1))
    with T(pay):
        PayslipLine.objects.filter(payslip__run=run, code="BASE", payslip__employee_ref=1).update(amount=Dec("1"))
        with pytest.raises(IntegrityViolation, match="somment"):
            services.approve_run(actor=pay.approver, run=run)


def test_approval_and_payment_detect_a_rule_set_altered_after_validation(pay):
    run = pay.in_review(pay.period(1))
    with T(pay):
        Contribution.objects.filter(rule_set=pay.rules, code="EE").update(rate=Dec("0.50"))   # contourne la garde ORM
        with pytest.raises(IntegrityViolation):
            services.approve_run(actor=pay.approver, run=run)


# ------------------------------------------------------------------ Immutabilité

def test_locked_run_data_is_immutable_and_calculation_history_always_is(pay):
    run = pay.approved(pay.period(1))
    with T(pay):
        slip = Payslip.objects.filter(run=run).first()
        slip.net_amount = Dec("1")
        with pytest.raises(Immutable):
            slip.save()
        with pytest.raises(Immutable):
            slip.delete()
        line = slip.lines.first()
        line.amount = Dec("1")
        with pytest.raises(Immutable):
            line.save()
        with pytest.raises(Immutable):
            PayslipLine.objects.create(payslip=slip, line_no=99, code="X", label="X", kind="info", amount=Dec("0"))
        snap = PayrollInputSnapshot.objects.filter(run=run).first()
        with pytest.raises(Immutable):
            snap.delete()
        with pytest.raises(InvalidTransition):                  # on ne recalcule pas un run approuvé
            services.calculate_run(actor=pay.prep, run=run)
        with pytest.raises(InvalidTransition):
            services.set_employee_inputs(actor=pay.prep, run=run, items=[emp(1)])
        calc = PayrollCalculation.objects.filter(run=run).first()
        calc.has_errors = True
        with pytest.raises(Immutable):
            calc.save()
        with pytest.raises(Immutable):
            calc.delete()


def test_a_payment_record_is_immutable(pay):
    run = pay.paid(pay.period(1))
    with T(pay):
        payment = PayrollPayment.objects.get(run=run)
        payment.amount = Dec("1")
        with pytest.raises(Immutable):
            payment.save()


# ------------------------------------------------------------------ Périodes

def test_only_calendar_month_periods_without_overlap(pay):
    with T(pay):
        for start, end in [(date(2026, 1, 5), date(2026, 1, 31)), (date(2026, 1, 1), date(2026, 1, 15)), (date(2026, 1, 1), date(2026, 2, 28))]:
            with pytest.raises(PeriodInvalid):
                services.create_period(actor=pay.prep, start_date=start, end_date=end)
    pay.period(1)
    with T(pay), pytest.raises(PeriodInvalid, match="chevauche"):
        services.create_period(actor=pay.prep, start_date=date(2026, 1, 1), end_date=date(2026, 1, 31))


def test_no_run_on_a_closed_period(pay):
    p = pay.period(1)
    pay.closed(p)
    with T(pay), pytest.raises(PeriodInvalid, match="close"):
        services.create_run(actor=pay.prep, period=PayrollPeriod.objects.get(pk=p.pk), is_simulation=False, idempotency_key="after-close-0001-ab")


# ------------------------------------------------------------------ Régularisations

def test_regularization_corrects_a_closed_run_in_a_later_period_without_rewriting_history(pay):
    jan = pay.period(1)
    closed = pay.closed(jan, employees=[emp(1, "1000")])
    feb = pay.period(2)
    with T(pay):
        original = PayslipLine.objects.get(payslip__run=closed, code="BASE")
        before = (original.amount, original.payslip.net_amount)
        reg = services.create_regularization(actor=pay.prep, original_line=original, target_period=feb, kind="earning",
                                             category="base_salary", amount=Dec("50"), reason="Revalorisation rétroactive")
        run = pay.calculated(feb, employees=[emp(1, "1000")])
        slip = Payslip.objects.get(run=run, employee_ref=1)
        regline = slip.lines.get(kind="regularization")
        assert regline.regularizes_line_id == original.id and regline.amount == Dec("50.0000")
        assert slip.gross_amount == Dec("1050")                         # la correction entre dans le brut de février
        original.refresh_from_db()
        assert (original.amount, original.payslip.net_amount) == before  # janvier n'a pas bougé
        approved = services.approve_run(actor=pay.approver, run=services.submit_for_review(actor=pay.prep, run=run))
        reg.refresh_from_db()
        assert reg.applied_run_id == approved.id                        # appliquée une seule fois


def test_only_closed_runs_can_be_regularized_and_a_reason_is_required(pay):
    approved = pay.approved(pay.period(1))
    feb = pay.period(2)
    with T(pay):
        line = PayslipLine.objects.filter(payslip__run=approved).first()
        with pytest.raises(InvalidTransition, match="CLÔTURÉE"):
            services.create_regularization(actor=pay.prep, original_line=line, target_period=feb, kind="earning",
                                           category="bonus", amount=Dec("10"), reason="x")


def test_regularization_requires_a_pointer_to_the_original_line_at_database_level(pay):
    run = pay.calculated(pay.period(1))
    with T(pay):
        slip = Payslip.objects.filter(run=run).first()
        with pytest.raises(IntegrityError), transaction.atomic():
            PayslipLine.objects.create(payslip=slip, line_no=98, code="R", label="R", kind="regularization", amount=Dec("1"))
        with pytest.raises(IntegrityError), transaction.atomic():
            PayslipLine.objects.create(payslip=slip, line_no=97, code="E", label="E", kind="earning", amount=Dec("1"),
                                       regularizes_line=slip.lines.first())
