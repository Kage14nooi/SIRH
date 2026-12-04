"""Types d'entrée/sortie du moteur. Tout est immuable (frozen) et sérialisable de façon canonique.

Le moteur ne connaît NI Django NI la base : il reçoit des entrées et des règles, il rend un résultat.
C'est ce qui le rend déterministe, rejouable et testable sans infrastructure.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

from .money import D, ROUNDING_MODES, ROUNDING_SCOPES, ZERO

ENGINE_VERSION = "1.0.0"  # À incrémenter à TOUT changement de logique : fait partie de la reproductibilité.

# Catégories d'éléments de rémunération. Le TRAITEMENT (cotisable ? imposable ?) de chacune est une
# donnée du jeu de règles (sourcée), jamais une valeur codée ici.
EARNING_CATEGORIES = ("base_salary", "bonus", "allowance", "benefit_in_kind", "overtime")
ELEMENT_KINDS = ("fixed_amount", "percent_of_base", "per_hour", "per_day")  # pas de formule libre (ADR D5)
LINE_KINDS = (
    "earning", "contribution_employee", "contribution_employer", "tax", "deduction", "regularization", "info",
)
BASE_CODES = ("gross", "basic_salary")  # vocabulaire d'assiettes fourni par le calculateur


class EngineInputError(ValueError):
    """Entrées ou règles invalides. `problems` liste TOUS les défauts (pas seulement le premier)."""

    def __init__(self, problems: list[str]):
        super().__init__("; ".join(problems))
        self.problems = problems


# ------------------------------------------------------------------ Entrées

@dataclass(frozen=True)
class PayElement:
    code: str
    label: str
    category: str  # une EARNING_CATEGORIES, ou "deduction"
    kind: str      # ELEMENT_KINDS
    amount: Decimal | None = None    # fixed_amount ; tarif pour per_hour / per_day
    rate: Decimal | None = None      # percent_of_base (fraction : 0.05 = 5 %)
    quantity: Decimal | None = None  # heures ou jours


@dataclass(frozen=True)
class OvertimeEntry:
    tier: str      # code de palier défini par le jeu de règles
    hours: Decimal


@dataclass(frozen=True)
class RegularizationInput:
    """Correction d'une ligne d'une période CLOSE, appliquée dans la période courante (jamais en réécrivant)."""
    code: str
    label: str
    kind: str       # "earning" : effet signé sur le BRUT ; "deduction" : effet signé sur les retenues
    category: str   # catégorie de la ligne corrigée (détermine le traitement cotisable/imposable)
    amount: Decimal  # signé : + sous-payé / retenue supplémentaire ; - trop-perçu / retenue annulée
    reason: str
    original_line_id: int | None = None


@dataclass(frozen=True)
class EmployeeInputs:
    employee_ref: int
    period_start: date
    period_end: date
    currency: str
    base_salary: Decimal       # salaire de base de la PÉRIODE entière
    working_days: Decimal      # jours ouvrés de la période (> 0)
    unpaid_absence_days: Decimal = ZERO
    standard_hours: Decimal | None = None  # heures normales de la période (requis si heures supplémentaires)
    overtime: tuple[OvertimeEntry, ...] = ()
    elements: tuple[PayElement, ...] = ()
    regularizations: tuple[RegularizationInput, ...] = ()


# ------------------------------------------------------------------ Règles

@dataclass(frozen=True)
class Ceiling:
    code: str
    amount: Decimal
    period_unit: str


@dataclass(frozen=True)
class ContributionRule:
    code: str
    label: str
    payer: str  # employee | employer
    rate: Decimal
    base_code: str
    ceiling_code: str | None = None
    deductible_from_tax: bool = False  # cotisation salariale déductible de l'assiette imposable
    source_ref: str | None = None


@dataclass(frozen=True)
class TaxBracket:
    lower: Decimal
    upper: Decimal | None
    rate: Decimal
    fixed_amount: Decimal = ZERO


@dataclass(frozen=True)
class Treatment:
    contributions: bool  # entre dans l'assiette des cotisations
    tax: bool            # entre dans l'assiette imposable


@dataclass(frozen=True)
class RuleSetData:
    country: str
    version: int
    currency: str
    decimals: int
    rounding_mode: str
    rounding_scope: str
    period_unit: str
    ceilings: dict[str, Ceiling]
    contributions: tuple[ContributionRule, ...]
    tax_code: str | None
    brackets: tuple[TaxBracket, ...]
    category_treatment: dict[str, Treatment]
    overtime_tiers: dict[str, Decimal]  # code de palier -> multiplicateur
    max_deduction_ratio: Decimal | None = None  # None = aucun plafond de retenue défini par la règle
    fictional: bool = False

    def validate(self) -> None:
        problems: list[str] = []
        if self.rounding_mode not in ROUNDING_MODES:
            problems.append(f"rounding_mode invalide : {self.rounding_mode}")
        if self.rounding_scope not in ROUNDING_SCOPES:
            problems.append(f"rounding_scope invalide : {self.rounding_scope}")
        if not 0 <= self.decimals <= 4:
            problems.append("decimals doit être entre 0 et 4")
        for c in self.contributions:
            if c.payer not in ("employee", "employer"):
                problems.append(f"{c.code}: payer invalide")
            if not ZERO <= c.rate <= 1:
                problems.append(f"{c.code}: taux hors [0, 1]")
            if c.base_code not in BASE_CODES:
                problems.append(f"{c.code}: assiette inconnue « {c.base_code} »")
            if c.ceiling_code and c.ceiling_code not in self.ceilings:
                problems.append(f"{c.code}: plafond inconnu « {c.ceiling_code} »")
        for ceiling in self.ceilings.values():
            if ceiling.amount < 0:
                problems.append(f"plafond {ceiling.code} négatif")
            if ceiling.period_unit != self.period_unit:
                problems.append(f"plafond {ceiling.code}: unité {ceiling.period_unit} != période {self.period_unit} (conversion non supportée)")
        previous_upper: Decimal | None = Decimal("-1")
        for b in sorted(self.brackets, key=lambda x: x.lower):
            if b.upper is not None and b.upper <= b.lower:
                problems.append(f"tranche [{b.lower}, {b.upper}] invalide")
            if not ZERO <= b.rate <= 1:
                problems.append(f"tranche {b.lower}: taux hors [0, 1]")
            if previous_upper is None or (previous_upper >= 0 and b.lower < previous_upper):
                problems.append(f"tranche {b.lower}: chevauchement")
            previous_upper = b.upper
        for tier, mult in self.overtime_tiers.items():
            if mult <= 0:
                problems.append(f"palier {tier}: multiplicateur <= 0")
        if self.max_deduction_ratio is not None and not ZERO < self.max_deduction_ratio <= 1:
            problems.append("max_deduction_ratio hors ]0, 1]")
        if problems:
            raise EngineInputError(problems)


# ------------------------------------------------------------------ Sortie

@dataclass(frozen=True)
class Line:
    code: str
    label: str
    kind: str
    category: str | None
    amount: Decimal  # effet SIGNÉ sur le net (gains +, retenues -) ; employeur/info : voir `kind`
    base_amount: Decimal | None = None
    rate: Decimal | None = None
    rule_ref: str | None = None
    regularizes_line_id: int | None = None


@dataclass(frozen=True)
class Control:
    code: str
    severity: str  # error | warning
    message: str


@dataclass(frozen=True)
class Totals:
    gross: Decimal
    employee_contributions: Decimal
    employer_contributions: Decimal
    tax: Decimal
    deductions: Decimal
    benefits_in_kind_offset: Decimal
    net: Decimal
    employer_cost: Decimal


@dataclass(frozen=True)
class CalculationResult:
    employee_ref: int
    lines: tuple[Line, ...]
    totals: Totals
    trace: tuple[dict[str, Any], ...]  # résultats intermédiaires, dans l'ordre du calcul
    controls: tuple[Control, ...]
    engine_version: str
    inputs_checksum: str
    rules_checksum: str
    parameters: dict[str, Any] = field(default_factory=dict)  # arrondi, devise, période : ce qui a été utilisé

    @property
    def has_errors(self) -> bool:
        return any(c.severity == "error" for c in self.controls)


# ------------------------------------------------------------------ Analyse (dict JSON -> types)

def _dec(value, name: str, problems: list[str], *, required=True, minimum: Decimal | None = None) -> Decimal | None:
    if value is None:
        if required:
            problems.append(f"{name} requis")
        return None
    try:
        result = D(value)
    except (TypeError, InvalidOperation):
        problems.append(f"{name} : nombre invalide")
        return None
    if not result.is_finite():
        problems.append(f"{name} : valeur non finie")
        return None
    if minimum is not None and result < minimum:
        problems.append(f"{name} : doit être >= {minimum}")
    return result


def parse_inputs(data: dict) -> EmployeeInputs:
    """Valide ET convertit. Tous les défauts sont rapportés ensemble. Les nombres arrivent en `str`
    (JSON) : un `float` est refusé."""
    problems: list[str] = []
    try:
        start, end = date.fromisoformat(data["period_start"]), date.fromisoformat(data["period_end"])
        if end < start:
            problems.append("period_end avant period_start")
    except (KeyError, ValueError, TypeError):
        problems.append("period_start / period_end : dates ISO requises")
        start = end = date.min
    employee_ref = data.get("employee_ref")
    if not isinstance(employee_ref, int) or isinstance(employee_ref, bool) or employee_ref <= 0:
        problems.append("employee_ref : entier positif requis")
    currency = data.get("currency")
    if not (isinstance(currency, str) and len(currency) == 3 and currency.isupper()):
        problems.append("currency : code ISO 4217 sur 3 lettres majuscules requis")

    base = _dec(data.get("base_salary"), "base_salary", problems, minimum=ZERO)
    working = _dec(data.get("working_days"), "working_days", problems, minimum=Decimal("0.0001"))
    absence = _dec(data.get("unpaid_absence_days", "0"), "unpaid_absence_days", problems, minimum=ZERO) or ZERO
    hours = _dec(data.get("standard_hours"), "standard_hours", problems, required=False, minimum=Decimal("0.0001"))
    if working is not None and absence > working:
        problems.append("unpaid_absence_days > working_days")

    overtime = []
    for i, o in enumerate(data.get("overtime", [])):
        h = _dec(o.get("hours"), f"overtime[{i}].hours", problems, minimum=ZERO)
        if not o.get("tier"):
            problems.append(f"overtime[{i}].tier requis")
        elif h is not None:
            overtime.append(OvertimeEntry(str(o["tier"]), h))
    if overtime and hours is None:
        problems.append("standard_hours requis quand il y a des heures supplémentaires")

    elements = []
    for i, e in enumerate(data.get("elements", [])):
        name = f"elements[{i}]"
        category, kind = e.get("category"), e.get("kind")
        if category not in (*EARNING_CATEGORIES, "deduction") or category in ("base_salary", "overtime"):
            problems.append(f"{name}.category invalide : {category}")
        if kind not in ELEMENT_KINDS:
            problems.append(f"{name}.kind invalide : {kind}")
        amount = _dec(e.get("amount"), f"{name}.amount", problems, required=kind in ("fixed_amount", "per_hour", "per_day"), minimum=ZERO)
        rate = _dec(e.get("rate"), f"{name}.rate", problems, required=kind == "percent_of_base", minimum=ZERO)
        qty = _dec(e.get("quantity"), f"{name}.quantity", problems, required=kind in ("per_hour", "per_day"), minimum=ZERO)
        if not e.get("code") or not e.get("label"):
            problems.append(f"{name}: code et label requis")
        elements.append(PayElement(str(e.get("code", "")), str(e.get("label", "")), str(category), str(kind), amount, rate, qty))

    regs = []
    for i, r in enumerate(data.get("regularizations", [])):
        name = f"regularizations[{i}]"
        amount = _dec(r.get("amount"), f"{name}.amount", problems)
        if r.get("kind") not in ("earning", "deduction"):
            problems.append(f"{name}.kind doit être earning ou deduction")
        if r.get("category") not in (*EARNING_CATEGORIES, "deduction"):
            problems.append(f"{name}.category invalide")
        if not r.get("reason"):
            problems.append(f"{name}.reason requis (traçabilité)")
        if amount is not None:
            regs.append(RegularizationInput(
                str(r.get("code", "REG")), str(r.get("label", "")), str(r.get("kind")), str(r.get("category")),
                amount, str(r.get("reason", "")), r.get("original_line_id"),
            ))
    if problems:
        raise EngineInputError(problems)
    return EmployeeInputs(
        employee_ref=employee_ref, period_start=start, period_end=end, currency=currency,
        base_salary=base, working_days=working, unpaid_absence_days=absence, standard_hours=hours,
        overtime=tuple(overtime), elements=tuple(elements), regularizations=tuple(regs),
    )


def inputs_to_dict(inputs: EmployeeInputs) -> dict:
    """Forme canonique (pour l'empreinte et l'instantané). Inverse de `parse_inputs`."""
    def opt(x):
        return None if x is None else format(x, "f")
    return {
        "employee_ref": inputs.employee_ref,
        "period_start": inputs.period_start.isoformat(), "period_end": inputs.period_end.isoformat(),
        "currency": inputs.currency, "base_salary": format(inputs.base_salary, "f"),
        "working_days": format(inputs.working_days, "f"),
        "unpaid_absence_days": format(inputs.unpaid_absence_days, "f"),
        "standard_hours": opt(inputs.standard_hours),
        "overtime": [{"tier": o.tier, "hours": format(o.hours, "f")} for o in inputs.overtime],
        "elements": [
            {"code": e.code, "label": e.label, "category": e.category, "kind": e.kind,
             "amount": opt(e.amount), "rate": opt(e.rate), "quantity": opt(e.quantity)}
            for e in inputs.elements
        ],
        "regularizations": [
            {"code": r.code, "label": r.label, "kind": r.kind, "category": r.category,
             "amount": format(r.amount, "f"), "reason": r.reason, "original_line_id": r.original_line_id}
            for r in inputs.regularizations
        ],
    }


def rules_to_dict(rules: RuleSetData) -> dict:
    """Forme canonique des règles (empreinte stockée : détecte toute altération après validation)."""
    return {
        "country": rules.country, "version": rules.version, "currency": rules.currency,
        "decimals": rules.decimals, "rounding_mode": rules.rounding_mode, "rounding_scope": rules.rounding_scope,
        "period_unit": rules.period_unit, "fictional": rules.fictional,
        "ceilings": {k: {"amount": format(v.amount, "f"), "period_unit": v.period_unit} for k, v in sorted(rules.ceilings.items())},
        "contributions": [
            {"code": c.code, "label": c.label, "payer": c.payer, "rate": format(c.rate, "f"), "base_code": c.base_code,
             "ceiling_code": c.ceiling_code, "deductible_from_tax": c.deductible_from_tax, "source_ref": c.source_ref}
            for c in sorted(rules.contributions, key=lambda c: (c.code, c.payer))
        ],
        "tax_code": rules.tax_code,
        "brackets": [
            {"lower": format(b.lower, "f"), "upper": None if b.upper is None else format(b.upper, "f"),
             "rate": format(b.rate, "f"), "fixed_amount": format(b.fixed_amount, "f")}
            for b in sorted(rules.brackets, key=lambda b: b.lower)
        ],
        "category_treatment": {k: {"contributions": v.contributions, "tax": v.tax} for k, v in sorted(rules.category_treatment.items())},
        "overtime_tiers": {k: format(v, "f") for k, v in sorted(rules.overtime_tiers.items())},
        "max_deduction_ratio": None if rules.max_deduction_ratio is None else format(rules.max_deduction_ratio, "f"),
    }
