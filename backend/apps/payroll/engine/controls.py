"""Contrôles de cohérence après calcul. Une erreur bloque le passage en revue ; un avertissement est rapporté."""
from __future__ import annotations

from decimal import Decimal

from .money import ZERO
from .types import Control, EmployeeInputs, Line, RuleSetData, Totals


def run_controls(inputs: EmployeeInputs, rules: RuleSetData, lines: list[Line], totals: Totals) -> list[Control]:
    out: list[Control] = []

    # Identité comptable : le net recalculé depuis les LIGNES doit égaler le net des totaux.
    effect = sum((ln.amount for ln in lines if ln.kind != "contribution_employer"), ZERO)
    # Arrondi « sur le total » : 5 totaux arrondis une fois chacun => écart possible <= 5 x 0,5 unité (borné à 3).
    unit = Decimal(1).scaleb(-rules.decimals)
    tolerance = 3 * unit if rules.rounding_scope == "total" else ZERO
    if abs(effect - totals.net) > tolerance:
        out.append(Control("NET_IDENTITY", "error",
                           f"net des lignes ({effect}) != net des totaux ({totals.net})"))

    if totals.net < 0:
        out.append(Control("NEGATIVE_NET", "error", f"net négatif ({totals.net}) : retenues supérieures aux gains"))
    if totals.gross <= 0:
        out.append(Control("NON_POSITIVE_GROSS", "warning", "brut nul ou négatif"))

    if rules.max_deduction_ratio is not None and totals.gross > 0:
        limit = totals.gross * rules.max_deduction_ratio
        if totals.deductions > limit:
            out.append(Control("DEDUCTION_LIMIT", "error",
                               f"retenues ({totals.deductions}) > plafond défini par la règle ({limit})"))

    if inputs.unpaid_absence_days > 0 and totals.gross < 0:
        out.append(Control("ABSENCE_EXCEEDS_PAY", "error", "absences supérieures à la rémunération"))
    if rules.fictional:
        out.append(Control("FICTIONAL_RULES", "warning",
                           "règles FICTIVES : résultat sans valeur légale, simulation uniquement"))
    return out
