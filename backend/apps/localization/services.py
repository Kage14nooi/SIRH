"""Cycle de vie des jeux de règles : construction pour le moteur, sourcing, validation, résolution par date."""
from datetime import date
from decimal import Decimal

from django.db import transaction
from django.utils import timezone

from apps.core import events
from apps.payroll.engine.hashing import checksum
from apps.payroll.engine.types import (
    Ceiling, ContributionRule, EngineInputError, RuleSetData, TaxBracket, Treatment, rules_to_dict,
)

from .models import RuleSet


class RuleSetUnavailable(Exception):
    """Aucun jeu de règles utilisable pour ce pays et cette date."""


class RuleSetIntegrityError(Exception):
    """Les valeurs d'un jeu validé ne correspondent plus à l'empreinte enregistrée à la validation."""


class RuleSetNotValidatable(Exception):
    def __init__(self, problems: list[str]):
        super().__init__("; ".join(problems))
        self.problems = problems


def _dec(value) -> Decimal:
    return Decimal(str(value))


def to_engine_data(rule_set: RuleSet) -> RuleSetData:
    """Construit les règles du moteur depuis la base. Aucune valeur par défaut légale : un paramètre absent
    reste absent et le moteur échoue (fermé) plutôt que de deviner."""
    p = rule_set.payroll_parameters or {}
    tax_codes = sorted({b.tax_code for b in rule_set.brackets.all()})
    if len(tax_codes) > 1:
        raise EngineInputError([f"plusieurs impôts dans un même jeu ({tax_codes}) : non supporté par le moteur générique"])
    if "currency_decimals" not in p:
        raise EngineInputError(["payroll_parameters.currency_decimals absent (à sourcer, jamais déduit)"])
    ratio = p.get("max_deduction_ratio")
    data = RuleSetData(
        country=rule_set.country_code, version=rule_set.version, currency=rule_set.currency_code,
        decimals=int(p["currency_decimals"]), rounding_mode=rule_set.rounding_mode, rounding_scope=rule_set.rounding_scope,
        period_unit=p.get("period_unit", "month"),
        ceilings={c.code: Ceiling(c.code, _dec(c.amount), c.period_unit) for c in rule_set.ceilings.all()},
        contributions=tuple(
            ContributionRule(c.code, c.label, c.payer, _dec(c.rate), c.base_code, c.ceiling_code, c.deductible_from_tax, c.source_ref)
            for c in rule_set.contributions.all()
        ),
        tax_code=tax_codes[0] if tax_codes else None,
        brackets=tuple(
            TaxBracket(_dec(b.lower_bound), None if b.upper_bound is None else _dec(b.upper_bound), _dec(b.rate), _dec(b.fixed_amount))
            for b in rule_set.brackets.all()
        ),
        category_treatment={k: Treatment(bool(v["contributions"]), bool(v["tax"])) for k, v in (p.get("category_treatment") or {}).items()},
        overtime_tiers={k: _dec(v) for k, v in (p.get("overtime_tiers") or {}).items()},
        max_deduction_ratio=None if ratio is None else _dec(ratio),
        fictional=rule_set.is_fictional,
    )
    data.validate()
    return data


def compute_checksum(rule_set: RuleSet) -> str:
    return checksum(rules_to_dict(to_engine_data(rule_set)))


def verify_integrity(rule_set: RuleSet) -> RuleSetData:
    """Reconstruit les règles et, si le jeu est validé, vérifie l'empreinte figée à la validation."""
    data = to_engine_data(rule_set)
    # Validé OU déprécié : un ancien run qui s'y réfère doit rester vérifiable.
    if rule_set.status in ("validated", "deprecated") and rule_set.rules_checksum and checksum(rules_to_dict(data)) != rule_set.rules_checksum:
        raise RuleSetIntegrityError(f"{rule_set}: valeurs modifiées depuis la validation (empreinte différente)")
    return data


def _missing_sources(rule_set: RuleSet) -> list[str]:
    missing = []
    for label, rows in (("plafond", rule_set.ceilings.all()), ("cotisation", rule_set.contributions.all()), ("tranche", rule_set.brackets.all())):
        for row in rows:
            if not (row.source_ref or "").strip():
                missing.append(f"{label} {getattr(row, 'code', getattr(row, 'lower_bound', ''))} sans source_ref")
    return missing


@transaction.atomic
def mark_sourced(rule_set: RuleSet) -> RuleSet:
    """draft -> sourced : toutes les valeurs légales citent leur référence."""
    problems = _missing_sources(rule_set) + ([] if (rule_set.source_url or "").strip() else ["source_url manquante"])
    if rule_set.status != "draft":
        problems.append(f"statut {rule_set.status} : seul « draft » peut devenir « sourced »")
    if problems:
        raise RuleSetNotValidatable(problems)
    rule_set.status = "sourced"
    rule_set.save()
    return rule_set


@transaction.atomic
def validate_rule_set(rule_set: RuleSet, reviewer) -> RuleSet:
    """sourced -> validated, par un RELECTEUR humain (expert du pays). Fige l'empreinte des règles.
    Un jeu fictif est refusé : aucune relecture ne rend légale une valeur inventée."""
    problems = []
    if rule_set.is_fictional:
        problems.append("jeu FICTIF : ne peut pas être validé (simulation et tests uniquement)")
    if rule_set.status != "sourced":
        problems.append(f"statut {rule_set.status} : le jeu doit d'abord être « sourced »")
    if not (rule_set.source_url or "").strip():
        problems.append("source_url manquante")
    problems += _missing_sources(rule_set)
    try:
        data = to_engine_data(rule_set)
    except EngineInputError as exc:
        problems += exc.problems
        data = None
    if reviewer is None or not getattr(reviewer, "pk", None):
        problems.append("relecteur requis")
    if problems:
        raise RuleSetNotValidatable(problems)
    rule_set.status = "validated"
    rule_set.payroll_status = "validated"
    rule_set.reviewed_by = reviewer
    rule_set.reviewed_at = timezone.now()
    rule_set.rules_checksum = checksum(rules_to_dict(data))
    rule_set.save()
    events.publish("ruleset.validated", aggregate_type="rule_set", aggregate_id=rule_set.id, company_id=None,
                   changes={"country": rule_set.country_code, "version": rule_set.version})
    return rule_set


@transaction.atomic
def deprecate_rule_set(rule_set: RuleSet) -> RuleSet:
    """validated -> deprecated : le jeu ne sert plus aux NOUVELLES paies ; les runs passés restent vérifiables."""
    if rule_set.status != "validated":
        raise RuleSetNotValidatable(["seul un jeu validé peut être déprécié"])
    rule_set.status = "deprecated"
    rule_set.payroll_status = "unavailable"  # contrainte : paie « validée » exige un jeu validé
    rule_set.save()
    events.publish("ruleset.deprecated", aggregate_type="rule_set", aggregate_id=rule_set.id, company_id=None)
    return rule_set


def resolve_rule_set(country_code: str, on_date: date, *, allow_unvalidated: bool = False) -> RuleSet:
    """Jeu applicable à une date. Par défaut : uniquement `validated` + `payroll_status=validated` (paie officielle).
    `allow_unvalidated` (simulation) accepte aussi draft/sourced/fictifs, jamais `deprecated` ni `unavailable`."""
    qs = RuleSet.objects.filter(country_code=country_code, valid_from__lte=on_date).exclude(valid_to__lt=on_date)
    if allow_unvalidated:
        qs = qs.filter(status__in=("draft", "sourced", "validated")).exclude(payroll_status="unavailable")
    else:
        qs = qs.filter(status="validated", payroll_status="validated", is_fictional=False)
    rule_set = qs.order_by("-valid_from", "-version").first()
    if rule_set is None:
        raise RuleSetUnavailable(
            f"Aucun jeu de règles {'utilisable' if allow_unvalidated else 'VALIDÉ'} pour {country_code} au {on_date}."
        )
    return rule_set
