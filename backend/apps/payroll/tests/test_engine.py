"""Moteur de calcul : pur (sans base de données). Règles FICTIVES (voir fixtures.py)."""
import random
from decimal import Decimal as Dec

import pytest

from apps.payroll.engine.calculator import calculate
from apps.payroll.engine.hashing import canonical_json, checksum
from apps.payroll.engine.money import D, Rounder
from apps.payroll.engine.types import (
    ENGINE_VERSION, ContributionRule, EngineInputError, TaxBracket, Treatment, inputs_to_dict, parse_inputs,
    rules_to_dict,
)

from .fixtures import employee_inputs, fictional_rules


def line(result, code):
    return next(ln for ln in result.lines if ln.code == code)


def step(result, name):
    return next(t for t in result.trace if t["step"] == name)


# ------------------------------------------------------------------ Calcul nominal (vérifié à la main)

def test_nominal_payslip_matches_hand_calculation():
    r = calculate(employee_inputs(), fictional_rules())
    # brut 1000 ; cotisation salariale 5 % de min(1000, plafond 800) = 40 ; employeur 8 % x 800 = 64
    assert r.totals.gross == Dec("1000.00")
    assert line(r, "FIC_PENSION_EE").amount == Dec("-40.00") and line(r, "FIC_PENSION_EE").base_amount == Dec("800.00")
    assert r.totals.employer_contributions == Dec("64.00")
    # assiette imposable = 1000 - 40 (déductible) = 960 ; barème : 0 % jusqu'à 500 puis 10 % => 46
    assert r.totals.tax == Dec("46.00")
    assert r.totals.net == Dec("914.00")
    assert r.totals.employer_cost == Dec("1064.00")
    assert not r.has_errors


def test_absence_overtime_elements_and_deductions():
    r = calculate(
        employee_inputs(
            base_salary="2000", unpaid_absence_days="2", standard_hours="160",
            overtime=[{"tier": "T1", "hours": "10"}],
            elements=[
                {"code": "BONUS", "label": "Prime", "category": "bonus", "kind": "fixed_amount", "amount": "100"},
                {"code": "TRANSPORT", "label": "Transport", "category": "allowance", "kind": "per_day", "amount": "2", "quantity": "18"},
                {"code": "PCT", "label": "5 % du base", "category": "bonus", "kind": "percent_of_base", "rate": "0.05"},
                {"code": "ADVANCE", "label": "Acompte", "category": "deduction", "kind": "fixed_amount", "amount": "50"},
            ],
        ),
        fictional_rules(),
    )
    assert line(r, "ABSENCE").amount == Dec("-200.00")                      # 2000 / 20 x 2
    assert line(r, "OT_T1").amount == Dec("156.25")                         # (2000/160 = 12,5) x 10 x 1,25
    assert line(r, "TRANSPORT").amount == Dec("36.00") and line(r, "PCT").amount == Dec("100.00")
    assert r.totals.gross == Dec("2192.25")                                  # 2000-200+156.25+100+36+100
    assert line(r, "ADVANCE").amount == Dec("-50.00") and r.totals.deductions == Dec("50.00")
    assert r.totals.net == r.totals.gross - r.totals.employee_contributions - r.totals.tax - Dec("50.00")


def test_benefit_in_kind_is_in_gross_but_not_paid_in_cash():
    without = calculate(employee_inputs(), fictional_rules())
    with_bik = calculate(
        employee_inputs(elements=[{"code": "CAR", "label": "Véhicule", "category": "benefit_in_kind", "kind": "fixed_amount", "amount": "100"}]),
        fictional_rules(),
    )
    assert with_bik.totals.gross == without.totals.gross + 100
    assert with_bik.totals.benefits_in_kind_offset == Dec("100.00")
    # Le net n'augmente que de l'écart de cotisations/impôt dû à l'avantage, jamais de 100 en espèces.
    assert with_bik.totals.net <= without.totals.net


def test_treatment_comes_from_the_rule_set_not_from_code():
    rules = fictional_rules(category_treatment={**fictional_rules().category_treatment, "bonus": Treatment(False, False)})
    inputs = employee_inputs(elements=[{"code": "B", "label": "Prime", "category": "bonus", "kind": "fixed_amount", "amount": "300"}])
    treated, untreated = calculate(inputs, fictional_rules()), calculate(inputs, rules)
    assert untreated.totals.gross == treated.totals.gross == Dec("1300.00")
    assert untreated.totals.tax < treated.totals.tax                     # prime hors assiette imposable : moins d'impôt
    assert step(untreated, "assiettes")["gross_subject_to_contributions"] == "1000.00"


def test_ceiling_caps_the_contribution_base():
    low = calculate(employee_inputs(base_salary="500"), fictional_rules())
    high = calculate(employee_inputs(base_salary="5000"), fictional_rules())
    assert line(low, "FIC_PENSION_EE").base_amount == Dec("500.00")
    assert line(high, "FIC_PENSION_EE").base_amount == Dec("800.00") and line(high, "FIC_PENSION_EE").amount == Dec("-40.00")


def test_progressive_tax_with_fixed_amount_and_open_top_bracket():
    rules = fictional_rules(
        contributions=(),
        brackets=(TaxBracket(Dec("0"), Dec("1000"), Dec("0")), TaxBracket(Dec("1000"), Dec("2000"), Dec("0.10"), Dec("5")),
                  TaxBracket(Dec("2000"), None, Dec("0.30"), Dec("10"))),
    )
    r = calculate(employee_inputs(base_salary="2500"), rules)
    # (2000-1000) x 0,10 + 5 = 105 ; (2500-2000) x 0,30 + 10 = 160 ; total 265
    assert r.totals.tax == Dec("265.00")
    assert [Dec(b["tax"]) for b in step(r, "impot")["brackets"]] == [Dec("0"), Dec("105"), Dec("160")]  # détail tracé (tranche à 0 % incluse)
    assert calculate(employee_inputs(base_salary="900"), rules).totals.tax == 0


# ------------------------------------------------------------------ Arrondi

@pytest.mark.parametrize("mode,value,expected", [
    ("half_up", "0.125", "0.13"), ("half_up", "-0.125", "-0.13"),
    ("half_even", "0.125", "0.12"), ("half_even", "0.135", "0.14"),
    ("down", "0.129", "0.12"), ("down", "-0.129", "-0.12"),
    ("up", "0.121", "0.13"), ("up", "-0.121", "-0.13"),
])
def test_rounding_modes(mode, value, expected):
    assert Rounder(mode, 2).currency(Dec(value)) == Dec(expected)


def test_rounding_scope_line_vs_total_gives_documented_difference():
    rules = lambda scope: fictional_rules(  # noqa: E731
        rounding_scope=scope, ceilings={}, brackets=(), tax_code=None,
        contributions=tuple(ContributionRule(f"C{i}", f"C{i}", "employee", Dec("0.333333"), "gross") for i in range(3)),
    )
    inputs = employee_inputs(base_salary="100")
    by_line, by_total = calculate(inputs, rules("line")), calculate(inputs, rules("total"))
    assert by_line.totals.employee_contributions == Dec("99.99")    # 3 x 33,33 arrondis ligne par ligne
    assert by_total.totals.employee_contributions == Dec("100.00")  # 99,9999 arrondi une seule fois
    assert not by_line.has_errors and not by_total.has_errors       # l'identité reste valide dans les deux portées


def test_amounts_use_decimal_never_float():
    with pytest.raises(TypeError):
        D(0.1)
    assert D("0.1") + D("0.2") == Dec("0.3")
    with pytest.raises(EngineInputError):
        employee_inputs(base_salary=1000.5)  # un nombre JSON binaire est refusé


# ------------------------------------------------------------------ Régularisations

def test_regularization_flows_through_gross_and_keeps_traceability():
    r = calculate(
        employee_inputs(regularizations=[
            {"code": "REG_BONUS", "label": "Prime juin sous-payée", "kind": "earning", "category": "bonus", "amount": "50",
             "reason": "Erreur de saisie période 2025-06", "original_line_id": 42},
            {"code": "REG_ADV", "label": "Acompte trop retenu", "kind": "deduction", "category": "deduction", "amount": "-20",
             "reason": "Retenue en double", "original_line_id": 43},
        ]),
        fictional_rules(),
    )
    reg = line(r, "REG_BONUS")
    assert reg.kind == "regularization" and reg.regularizes_line_id == 42 and reg.amount == Dec("50.00")
    assert r.totals.gross == Dec("1050.00")                              # entre dans le brut, donc dans les assiettes
    assert line(r, "REG_ADV").amount == Dec("20.00") and r.totals.deductions == Dec("-20.00")  # retenue annulée : net +20


def test_regularization_requires_a_reason():
    with pytest.raises(EngineInputError, match="reason"):
        employee_inputs(regularizations=[{"code": "R", "label": "x", "kind": "earning", "category": "bonus", "amount": "1"}])


# ------------------------------------------------------------------ Validations (échec fermé)

def test_missing_category_treatment_is_an_error_not_a_guess():
    rules = fictional_rules(category_treatment={"base_salary": Treatment(True, True)})
    with pytest.raises(EngineInputError, match="allowance"):
        calculate(employee_inputs(elements=[{"code": "A", "label": "A", "category": "allowance", "kind": "fixed_amount", "amount": "10"}]), rules)


def test_currency_mismatch_and_unknown_overtime_tier():
    with pytest.raises(EngineInputError, match="devise"):
        calculate(employee_inputs(currency="USD"), fictional_rules())
    with pytest.raises(EngineInputError, match="palier"):
        calculate(employee_inputs(standard_hours="160", overtime=[{"tier": "T9", "hours": "1"}]), fictional_rules())


@pytest.mark.parametrize("bad,message", [
    ({"base_salary": "-1"}, "base_salary"),
    ({"working_days": "0"}, "working_days"),
    ({"unpaid_absence_days": "21"}, "unpaid_absence_days > working_days"),
    ({"overtime": [{"tier": "T1", "hours": "2"}]}, "standard_hours"),
    ({"currency": "xts"}, "currency"),
    ({"period_end": "2025-12-31"}, "period_end avant"),
    ({"employee_ref": 0}, "employee_ref"),
    ({"base_salary": "abc"}, "base_salary"),
    ({"base_salary": "NaN"}, "non finie"),
    ({"elements": [{"code": "X", "label": "X", "category": "base_salary", "kind": "fixed_amount", "amount": "1"}]}, "category"),
])
def test_invalid_inputs_are_rejected_with_all_problems(bad, message):
    with pytest.raises(EngineInputError, match=message):
        employee_inputs(**bad)


def test_all_problems_are_reported_together():
    with pytest.raises(EngineInputError) as info:
        employee_inputs(base_salary="-1", working_days="0", currency="x")
    assert len(info.value.problems) >= 3


def test_invalid_rule_sets_are_refused():
    for bad, message in [
        (dict(rounding_mode="banker"), "rounding_mode"),
        (dict(decimals=5), "decimals"),
        (dict(brackets=(TaxBracket(Dec("0"), Dec("100"), Dec("0.1")), TaxBracket(Dec("50"), None, Dec("0.2")))), "chevauchement"),
        (dict(contributions=(ContributionRule("X", "X", "employee", Dec("1.5"), "gross"),)), "taux"),
        (dict(contributions=(ContributionRule("X", "X", "employee", Dec("0.1"), "gross", "NOPE"),)), "plafond inconnu"),
        (dict(ceilings={"FIC_CEIL": __import__("apps.payroll.engine.types", fromlist=["Ceiling"]).Ceiling("FIC_CEIL", Dec("1"), "week")}), "unité"),
    ]:
        with pytest.raises(EngineInputError, match=message):
            calculate(employee_inputs(), fictional_rules(**bad))


# ------------------------------------------------------------------ Contrôles

def test_negative_net_is_a_blocking_control():
    r = calculate(
        employee_inputs(elements=[{"code": "LOAN", "label": "Prêt", "category": "deduction", "kind": "fixed_amount", "amount": "5000"}]),
        fictional_rules(),
    )
    assert r.has_errors and "NEGATIVE_NET" in {c.code for c in r.controls}


def test_deduction_limit_only_applies_when_the_rule_defines_one():
    inputs = employee_inputs(elements=[{"code": "L", "label": "L", "category": "deduction", "kind": "fixed_amount", "amount": "600"}])
    assert "DEDUCTION_LIMIT" not in {c.code for c in calculate(inputs, fictional_rules()).controls}
    limited = calculate(inputs, fictional_rules(max_deduction_ratio=Dec("0.5")))
    assert "DEDUCTION_LIMIT" in {c.code for c in limited.controls}


def test_fictional_rules_are_flagged_in_every_result():
    r = calculate(employee_inputs(), fictional_rules())
    assert "FICTIONAL_RULES" in {c.code for c in r.controls} and r.parameters["fictional"] is True
    assert "FICTIONAL_RULES" not in {c.code for c in calculate(employee_inputs(), fictional_rules(fictional=False)).controls}


# ------------------------------------------------------------------ Reproductibilité

def test_same_inputs_and_rules_give_identical_results_and_hashes():
    a, b = calculate(employee_inputs(), fictional_rules()), calculate(employee_inputs(), fictional_rules())
    assert a == b and a.inputs_checksum == b.inputs_checksum and a.rules_checksum == b.rules_checksum
    assert a.engine_version == ENGINE_VERSION


def test_rule_or_input_change_changes_the_fingerprint():
    base = calculate(employee_inputs(), fictional_rules())
    assert calculate(employee_inputs(), fictional_rules(version=2)).rules_checksum != base.rules_checksum
    other_rate = fictional_rules(contributions=(ContributionRule("FIC_PENSION_EE", "x", "employee", Dec("0.06"), "gross", "FIC_CEIL"),))
    assert calculate(employee_inputs(), other_rate).rules_checksum != base.rules_checksum
    assert calculate(employee_inputs(base_salary="1001"), fictional_rules()).inputs_checksum != base.inputs_checksum


def test_canonical_hash_ignores_key_order_and_roundtrips():
    assert checksum({"a": 1, "b": Dec("1.50")}) == checksum({"b": Dec("1.50"), "a": 1})
    assert "e" not in canonical_json({"x": Dec("0.0000001")}).lower()
    original = employee_inputs(elements=[{"code": "B", "label": "B", "category": "bonus", "kind": "fixed_amount", "amount": "10"}])
    assert parse_inputs(inputs_to_dict(original)) == original
    assert rules_to_dict(fictional_rules()) == rules_to_dict(fictional_rules())


# ------------------------------------------------------------------ Propriétés sur entrées aléatoires (graine fixe)

def _random_case(rng: random.Random):
    elements = []
    for i in range(rng.randint(0, 4)):
        cat = rng.choice(["bonus", "allowance", "benefit_in_kind", "deduction"])
        kind = rng.choice(["fixed_amount", "percent_of_base", "per_day"])
        e = {"code": f"E{i}", "label": f"E{i}", "category": cat, "kind": kind}
        if kind == "fixed_amount":
            e["amount"] = str(Dec(rng.randint(0, 50000)) / 100)
        elif kind == "percent_of_base":
            e["rate"] = str(Dec(rng.randint(0, 3000)) / 10000)
        else:
            e.update(amount=str(Dec(rng.randint(0, 5000)) / 100), quantity=str(rng.randint(0, 22)))
        elements.append(e)
    return employee_inputs(
        base_salary=str(Dec(rng.randint(0, 900000)) / 100), working_days=str(rng.randint(1, 23)), standard_hours="160",
        unpaid_absence_days="0", elements=elements, overtime=[{"tier": rng.choice(["T1", "T2"]), "hours": str(rng.randint(0, 30))}],
    )


@pytest.mark.parametrize("scope", ["line", "total"])
def test_invariants_hold_on_random_inputs(scope):
    rng = random.Random(20260101)
    rules = fictional_rules(rounding_scope=scope)
    for _ in range(300):
        inputs = _random_case(rng)
        r = calculate(inputs, rules)
        assert r == calculate(inputs, rules)                                   # déterminisme
        assert "NET_IDENTITY" not in {c.code for c in r.controls}              # identité comptable
        assert r.totals.employer_cost == r.totals.gross + r.totals.employer_contributions
        assert r.totals.net == (r.totals.gross - r.totals.employee_contributions - r.totals.tax
                                - r.totals.deductions - r.totals.benefits_in_kind_offset)
        assert r.totals.tax >= 0 and r.totals.employee_contributions >= 0 and r.totals.employer_contributions >= 0
        for ln in r.lines:
            assert isinstance(ln.amount, Dec)
            assert ln.amount == ln.amount.quantize(Dec("0.01" if scope == "line" else "0.0001"))
        assert not _contains_float(r)


def _contains_float(obj) -> bool:
    if isinstance(obj, float):
        return True
    if isinstance(obj, (list, tuple)):
        return any(_contains_float(x) for x in obj)
    if isinstance(obj, dict):
        return any(_contains_float(v) for v in obj.values())
    if hasattr(obj, "__dataclass_fields__"):
        return any(_contains_float(getattr(obj, f)) for f in obj.__dataclass_fields__)
    return False
