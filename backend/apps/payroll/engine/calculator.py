"""Calculateur de paie générique, piloté par des DONNÉES (jeu de règles versionné).

Principes :
- Pur et déterministe : mêmes entrées + mêmes règles + même version du moteur => résultat identique.
- Aucune valeur légale codée ici : taux, plafonds, barèmes, traitement des catégories et paliers
  d'heures supplémentaires viennent du jeu de règles. Une donnée manquante est une ERREUR (échec fermé),
  jamais une valeur par défaut inventée.
- Decimal uniquement ; arrondi explicite (mode, portée, décimales de la devise) défini par le jeu de règles.

Convention de signe des lignes : `amount` = effet sur le NET (gains +, retenues -). Les cotisations
employeur n'affectent pas le net : leur montant est positif et sert au coût employeur.
"""
from __future__ import annotations

from decimal import Decimal

from .controls import run_controls
from .hashing import checksum
from .money import STORAGE_DP, ZERO, Rounder
from .types import (
    ENGINE_VERSION, CalculationResult, ContributionRule, EmployeeInputs, EngineInputError, Line,
    RuleSetData, Totals, inputs_to_dict, rules_to_dict,
)

_EARNING_CATS_WITH_TREATMENT = ("base_salary", "bonus", "allowance", "benefit_in_kind", "overtime")


def _rule_ref(kind: str, code: str, rules: RuleSetData) -> str:
    return f"{kind}:{code}@{rules.country}/v{rules.version}"


def calculate(inputs: EmployeeInputs, rules: RuleSetData) -> CalculationResult:
    rules.validate()
    problems = _check_compatibility(inputs, rules)
    if problems:
        raise EngineInputError(problems)

    rounder = Rounder(rules.rounding_mode, rules.decimals)
    by_line = rules.rounding_scope == "line"
    # Montant d'une ligne : arrondi à la devise (par ligne) ou à la précision de stockage (sur le total).
    line_q = rounder.currency if by_line else rounder.storage
    trace: list[dict] = []
    lines: list[Line] = []

    def add(line: Line) -> Line:
        lines.append(line)
        return line

    # -- 1. Éléments de base : salaire, absences, taux horaire/journalier --------------------------------
    base = inputs.base_salary
    daily = base / inputs.working_days
    hourly = base / inputs.standard_hours if inputs.standard_hours else None
    trace.append({"step": "taux", "daily_rate": _s(daily), "hourly_rate": None if hourly is None else _s(hourly),
                  "formula": "daily = base_salary / working_days ; hourly = base_salary / standard_hours"})

    add(Line("BASE", "Salaire de base", "earning", "base_salary", line_q(base), rule_ref="input:base_salary"))
    if inputs.unpaid_absence_days > 0:
        absence = -(daily * inputs.unpaid_absence_days)
        add(Line("ABSENCE", "Absences non rémunérées", "earning", "base_salary", line_q(absence),
                 base_amount=line_q(daily), rule_ref="input:unpaid_absence_days"))
        trace.append({"step": "absences", "days": _s(inputs.unpaid_absence_days), "amount": _s(absence)})

    # -- 2. Heures supplémentaires (multiplicateurs = données du jeu de règles) -----------------------------
    for o in inputs.overtime:
        multiplier = rules.overtime_tiers[o.tier]
        amount = o.hours * hourly * multiplier  # type: ignore[operator]  # hourly défini : validé en amont
        add(Line(f"OT_{o.tier}", f"Heures supplémentaires ({o.tier})", "earning", "overtime", line_q(amount),
                 base_amount=line_q(hourly), rate=multiplier, rule_ref=_rule_ref("overtime", o.tier, rules)))
        trace.append({"step": "heures_sup", "tier": o.tier, "hours": _s(o.hours), "multiplier": _s(multiplier), "amount": _s(amount)})

    # -- 3. Primes, indemnités, avantages, retenues saisies -------------------------------------------------
    deduction_lines: list[Line] = []
    for e in inputs.elements:
        if e.kind == "fixed_amount":
            amount, base_amount, rate = e.amount, None, None
        elif e.kind == "percent_of_base":
            amount, base_amount, rate = base * e.rate, line_q(base), e.rate
        else:  # per_hour / per_day
            amount, base_amount, rate = e.quantity * e.amount, line_q(e.amount), None
        if e.category == "deduction":
            deduction_lines.append(Line(e.code, e.label, "deduction", "deduction", -line_q(amount),
                                        base_amount=base_amount, rate=rate, rule_ref="input:element"))
        else:
            add(Line(e.code, e.label, "earning", e.category, line_q(amount), base_amount=base_amount, rate=rate,
                     rule_ref="input:element"))

    # -- 4. Régularisations de périodes closes (jamais de réécriture : lignes de correction) ------------------
    for r in inputs.regularizations:
        if r.kind == "earning":
            add(Line(r.code, r.label, "regularization", r.category, line_q(r.amount),
                     rule_ref="input:regularization", regularizes_line_id=r.original_line_id))
        else:
            deduction_lines.append(Line(r.code, r.label, "regularization", "deduction", -line_q(r.amount),
                                        rule_ref="input:regularization", regularizes_line_id=r.original_line_id))

    gross_lines = [ln for ln in lines if ln.kind in ("earning", "regularization")]
    gross_raw = sum((ln.amount for ln in gross_lines), ZERO)
    trace.append({"step": "brut", "gross": _s(gross_raw), "lines": [ln.code for ln in gross_lines]})

    # -- 5. Assiettes (traitement par catégorie = donnée du jeu de règles) ----------------------------------------
    def subject(flag: str) -> Decimal:
        return sum((ln.amount for ln in gross_lines if getattr(rules.category_treatment[ln.category], flag)), ZERO)

    contribution_base = subject("contributions")
    basic_lines = [ln for ln in gross_lines if ln.code in ("BASE", "ABSENCE")]
    basic_base = sum((ln.amount for ln in basic_lines if rules.category_treatment["base_salary"].contributions), ZERO)
    bases = {"gross": contribution_base, "basic_salary": basic_base}
    trace.append({"step": "assiettes", "gross_subject_to_contributions": _s(contribution_base),
                  "basic_salary_base": _s(basic_base), "taxable_gross_before_deductions": _s(subject("tax"))})

    # -- 6. Cotisations ------------------------------------------------------------------------------------------------
    employee_total_raw = employer_total_raw = deductible_raw = ZERO
    contribution_lines: list[Line] = []
    for c in sorted(rules.contributions, key=lambda c: (c.payer, c.code)):
        assiette = bases[c.base_code]
        capped = assiette
        if c.ceiling_code:
            capped = min(assiette, rules.ceilings[c.ceiling_code].amount)
        amount = max(capped, ZERO) * c.rate
        kind = "contribution_employee" if c.payer == "employee" else "contribution_employer"
        signed = -line_q(amount) if c.payer == "employee" else line_q(amount)
        contribution_lines.append(Line(c.code, c.label, kind, None, signed, base_amount=line_q(capped), rate=c.rate,
                                       rule_ref=_rule_ref("contribution", c.code, rules)))
        if c.payer == "employee":
            employee_total_raw += -signed
            if c.deductible_from_tax:
                deductible_raw += -signed
        else:
            employer_total_raw += signed
        trace.append({"step": "cotisation", "code": c.code, "payer": c.payer, "base": _s(assiette),
                      "ceiling": None if not c.ceiling_code else _s(rules.ceilings[c.ceiling_code].amount),
                      "base_applied": _s(capped), "rate": _s(c.rate), "amount": _s(amount)})
    lines.extend(contribution_lines)

    # -- 7. Impôt (barème progressif défini par le jeu de règles) -----------------------------------------------------
    taxable = max(subject("tax") - deductible_raw, ZERO)
    tax_raw, breakdown = _progressive_tax(taxable, rules)
    trace.append({"step": "impot", "taxable_base": _s(taxable), "deductible_contributions": _s(deductible_raw),
                  "brackets": breakdown, "tax": _s(tax_raw)})
    if rules.tax_code and rules.brackets:
        lines.append(Line(rules.tax_code, "Impôt sur le revenu", "tax", None, -line_q(tax_raw), base_amount=line_q(taxable),
                          rule_ref=_rule_ref("tax", rules.tax_code, rules)))

    # -- 8. Retenues et avantages en nature (non versés en espèces) -----------------------------------------------------------
    lines.extend(deduction_lines)
    bik_total = sum((ln.amount for ln in gross_lines if ln.category == "benefit_in_kind"), ZERO)
    if bik_total != 0:
        lines.append(Line("BIK_OFFSET", "Avantages en nature (non versés en espèces)", "deduction", "benefit_in_kind",
                          -bik_total, rule_ref="engine:bik_offset"))
        trace.append({"step": "avantages_en_nature", "offset": _s(-bik_total)})

    # -- 9. Totaux : arrondi ligne par ligne (somme exacte) ou une seule fois sur les totaux --------------------------------
    finalize = (lambda x: x) if by_line else rounder.currency
    gross = finalize(sum((ln.amount for ln in lines if ln.kind in ("earning", "regularization") and ln.category != "deduction"), ZERO))
    emp_contrib = finalize(-sum((ln.amount for ln in lines if ln.kind == "contribution_employee"), ZERO))
    er_contrib = finalize(sum((ln.amount for ln in lines if ln.kind == "contribution_employer"), ZERO))
    tax = finalize(-sum((ln.amount for ln in lines if ln.kind == "tax"), ZERO))
    deductions = finalize(-sum((ln.amount for ln in lines if ln.kind in ("deduction", "regularization") and ln.category == "deduction"), ZERO))
    bik_offset = finalize(-sum((ln.amount for ln in lines if ln.code == "BIK_OFFSET"), ZERO))
    net = gross - emp_contrib - tax - deductions - bik_offset  # l'avantage en nature est dans le brut mais non versé
    totals = Totals(gross=gross, employee_contributions=emp_contrib, employer_contributions=er_contrib, tax=tax,
                    deductions=deductions, benefits_in_kind_offset=bik_offset, net=net,
                    employer_cost=gross + er_contrib)
    trace.append({"step": "totaux", "gross": _s(gross), "employee_contributions": _s(emp_contrib), "tax": _s(tax),
                  "deductions": _s(deductions), "bik_offset": _s(bik_offset), "net": _s(net),
                  "employer_contributions": _s(er_contrib), "employer_cost": _s(totals.employer_cost)})

    controls = run_controls(inputs, rules, lines, totals)
    return CalculationResult(
        employee_ref=inputs.employee_ref, lines=tuple(lines), totals=totals, trace=tuple(trace), controls=tuple(controls),
        engine_version=ENGINE_VERSION, inputs_checksum=checksum(inputs_to_dict(inputs)),
        rules_checksum=checksum(rules_to_dict(rules)),
        parameters={"currency": rules.currency, "decimals": rules.decimals, "rounding_mode": rules.rounding_mode,
                    "rounding_scope": rules.rounding_scope, "period_unit": rules.period_unit,
                    "rule_set": f"{rules.country}/v{rules.version}", "fictional": rules.fictional,
                    "storage_decimals": STORAGE_DP},
    )


def _progressive_tax(taxable: Decimal, rules: RuleSetData) -> tuple[Decimal, list[dict]]:
    """Σ sur les tranches dont la borne basse est dépassée : (min(assiette, borne haute) - borne basse) x taux + montant fixe.
    C'est LE contrat du moteur : un pack doit exprimer son barème sous cette forme."""
    total = ZERO
    detail: list[dict] = []
    for b in sorted(rules.brackets, key=lambda x: x.lower):
        if taxable <= b.lower:
            continue
        top = taxable if b.upper is None else min(taxable, b.upper)
        part = (top - b.lower) * b.rate + b.fixed_amount
        total += part
        detail.append({"lower": _s(b.lower), "upper": None if b.upper is None else _s(b.upper),
                       "rate": _s(b.rate), "fixed": _s(b.fixed_amount), "tax": _s(part)})
    return total, detail


def _check_compatibility(inputs: EmployeeInputs, rules: RuleSetData) -> list[str]:
    problems: list[str] = []
    if inputs.currency != rules.currency:
        problems.append(f"devise des entrées ({inputs.currency}) != devise du jeu de règles ({rules.currency})")
    needed = {ln for ln in _EARNING_CATS_WITH_TREATMENT if ln == "base_salary"}
    needed |= {e.category for e in inputs.elements if e.category != "deduction"}
    needed |= {r.category for r in inputs.regularizations if r.kind == "earning"}
    if inputs.overtime:
        needed.add("overtime")
    for category in sorted(needed):
        if category not in rules.category_treatment:
            problems.append(f"traitement de la catégorie « {category} » absent du jeu de règles (non défini : refus de deviner)")
    for o in inputs.overtime:
        if o.tier not in rules.overtime_tiers:
            problems.append(f"palier d'heures supplémentaires « {o.tier} » absent du jeu de règles")
    return problems


def _s(value: Decimal | None) -> str | None:
    return None if value is None else format(value, "f")
