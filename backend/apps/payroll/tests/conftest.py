"""Fixtures de paie. Rappel : toutes les valeurs ci-dessous sont des VALEURS DE TEST, jamais des règles légales.
Pays « XA » (plage ISO usage libre) = jeu non fictif VALIDÉ pour exercer les flux officiels ; il n'est pas livré.
Pays « ZZ » = pack fictif livré (simulation uniquement)."""
from datetime import date
from decimal import Decimal as Dec
from types import SimpleNamespace

import pytest

from apps.core.tenant_context import tenant_context
from apps.localization import services as rules_services
from apps.localization.models import Contribution, PayCeiling, RuleSet, TaxBracket
from apps.payroll import permissions as pp
from apps.payroll import services

PARAMS = {
    "currency_decimals": 2,
    "period_unit": "month",
    "max_deduction_ratio": None,
    "category_treatment": {c: {"contributions": True, "tax": True} for c in ("base_salary", "bonus", "allowance", "benefit_in_kind", "overtime")},
    "overtime_tiers": {"T1": "1.25"},
}


def build_rule_set(country: str, *, validated: bool, reviewer=None, fictional=False, version=1, valid_from=date(2026, 1, 1)) -> RuleSet:
    rs = RuleSet.objects.create(
        country_code=country, version=version, valid_from=valid_from, currency_code="XTS", status="draft", payroll_status="draft",
        source_url="https://example.test/test-fixture", payroll_parameters=PARAMS, is_fictional=fictional, notes="TEST FIXTURE : aucune valeur légale",
    )
    PayCeiling.objects.create(rule_set=rs, code="CEIL", amount=Dec("800"), period_unit="month", source_ref="TEST-FIXTURE")
    Contribution.objects.create(rule_set=rs, code="EE", label="Test salarié", payer="employee", rate=Dec("0.05"), base_code="gross",
                                ceiling_code="CEIL", deductible_from_tax=True, source_ref="TEST-FIXTURE")
    Contribution.objects.create(rule_set=rs, code="ER", label="Test employeur", payer="employer", rate=Dec("0.08"), base_code="gross",
                                ceiling_code="CEIL", source_ref="TEST-FIXTURE")
    for lo, hi, rate in ((0, 500, "0"), (500, 1500, "0.10"), (1500, None, "0.20")):
        TaxBracket.objects.create(rule_set=rs, tax_code="TAX", lower_bound=Dec(lo), upper_bound=None if hi is None else Dec(hi),
                                  rate=Dec(rate), source_ref="TEST-FIXTURE")
    if validated:
        rules_services.mark_sourced(rs)
        rules_services.validate_rule_set(rs, reviewer)
        rs.refresh_from_db()
    return rs


@pytest.fixture
def reviewer(make_user):
    return make_user(email="reviewer@example.test")


@pytest.fixture
def official_rules(db, reviewer):
    return build_rule_set("XA", validated=True, reviewer=reviewer)


def emp(ref=1, base="1000", **extra):
    return {"employee_ref": ref, "base_salary": Dec(base), "working_days": Dec("20"), **extra}


@pytest.fixture
def pay(db, make_company, make_user, grant, official_rules):
    """Entreprise « XA » (jeu officiel de test) + trois personnes distinctes : préparateur, approbateur, payeur."""
    company = make_company(country="XA", currency="XTS")
    prep, approver, payer = make_user(), make_user(), make_user()
    grant(prep, company, [pp.RUN_READ, pp.RUN_PREPARE, pp.PERIOD_MANAGE, pp.PAYSLIP_READ, pp.CALCULATION_READ, pp.RULESET_READ])
    grant(approver, company, [pp.RUN_READ, pp.RUN_APPROVE, pp.PAYSLIP_READ])
    grant(payer, company, [pp.RUN_READ, pp.RUN_PAY, pp.RUN_CLOSE])
    ctx = SimpleNamespace(company=company, prep=prep, approver=approver, payer=payer, rules=official_rules, n=0)

    def period(month=1):
        with tenant_context(company.id):
            return services.create_period(actor=prep, start_date=date(2026, month, 1),
                                          end_date=date(2026, month, [31, 28, 31, 30][month - 1]))

    def run(period_obj, *, simulation=False, key=None):
        ctx.n += 1
        with tenant_context(company.id):
            return services.create_run(actor=prep, period=period_obj, is_simulation=simulation,
                                       idempotency_key=key or f"run-key-{ctx.n:04d}-abcdef")[0]

    def calculated(period_obj, employees=None, **kw):
        r = run(period_obj, **kw)
        with tenant_context(company.id):
            services.set_employee_inputs(actor=prep, run=r, items=employees or [emp(1), emp(2, "2000")])
            return services.calculate_run(actor=prep, run=r)

    def in_review(period_obj, **kw):
        r = calculated(period_obj, **kw)
        with tenant_context(company.id):
            return services.submit_for_review(actor=prep, run=r)

    def approved(period_obj, **kw):
        r = in_review(period_obj, **kw)
        with tenant_context(company.id):
            return services.approve_run(actor=approver, run=r)

    def paid(period_obj, **kw):
        r = approved(period_obj, **kw)
        with tenant_context(company.id):
            services.pay_run(actor=payer, run=r, reference="VIR-TEST-1", idempotency_key=f"pay-key-{r.id:04d}-abcdef")
            return PayrollRunRefresh(r)

    def closed(period_obj, **kw):
        r = paid(period_obj, **kw)
        with tenant_context(company.id):
            return services.close_run(actor=payer, run=r)

    ctx.period, ctx.run, ctx.calculated, ctx.in_review, ctx.approved, ctx.paid, ctx.closed = period, run, calculated, in_review, approved, paid, closed
    return ctx


def PayrollRunRefresh(run):
    run.refresh_from_db()
    return run
