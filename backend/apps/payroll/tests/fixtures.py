"""Jeux de règles FICTIFS pour les tests.

ATTENTION : tous les taux, plafonds, barèmes et multiplicateurs ci-dessous sont INVENTÉS pour tester la
mécanique du moteur. Ils ne correspondent à AUCUN pays. Pays « ZZ » et devise « XTS » sont des codes ISO
réservés (usage libre / tests) : ils ne peuvent pas être confondus avec une juridiction réelle.
"""
from datetime import date
from decimal import Decimal as Dec

from apps.payroll.engine.types import (
    Ceiling, ContributionRule, EmployeeInputs, RuleSetData, TaxBracket, Treatment, parse_inputs,
)

ALL_TREATED = {c: Treatment(contributions=True, tax=True) for c in ("base_salary", "bonus", "allowance", "benefit_in_kind", "overtime")}


def fictional_rules(**overrides) -> RuleSetData:
    base = dict(
        country="ZZ", version=1, currency="XTS", decimals=2, rounding_mode="half_up", rounding_scope="line",
        period_unit="month",
        ceilings={"FIC_CEIL": Ceiling("FIC_CEIL", Dec("800"), "month")},
        contributions=(
            ContributionRule("FIC_PENSION_EE", "Cotisation fictive salarié", "employee", Dec("0.05"), "gross",
                             "FIC_CEIL", deductible_from_tax=True),
            ContributionRule("FIC_PENSION_ER", "Cotisation fictive employeur", "employer", Dec("0.08"), "gross", "FIC_CEIL"),
        ),
        tax_code="FIC_TAX",
        brackets=(
            TaxBracket(Dec("0"), Dec("500"), Dec("0")),
            TaxBracket(Dec("500"), Dec("1500"), Dec("0.10")),
            TaxBracket(Dec("1500"), None, Dec("0.20")),
        ),
        category_treatment=dict(ALL_TREATED),
        overtime_tiers={"T1": Dec("1.25"), "T2": Dec("1.5")},
        max_deduction_ratio=None,
        fictional=True,
    )
    base.update(overrides)
    return RuleSetData(**base)


def employee_inputs(**overrides) -> EmployeeInputs:
    data = dict(
        employee_ref=1, period_start="2026-01-01", period_end="2026-01-31", currency="XTS",
        base_salary="1000", working_days="20",
    )
    data.update(overrides)
    return parse_inputs(data)


def jan(**kw):  # alias lisible
    return employee_inputs(**kw)


PERIOD = (date(2026, 1, 1), date(2026, 1, 31))
