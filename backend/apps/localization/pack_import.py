"""Import d'un pack pays (pack.yml) vers un jeu de règles BROUILLON.

Le fichier ne peut jamais produire un jeu `validated` : la validation exige un relecteur humain et passe par
`services.validate_rule_set`. Un squelette sans valeurs (les 61 packs actuels) est refusé avec un message clair.
"""
from datetime import date
from decimal import Decimal
from pathlib import Path

import yaml
from django.db import transaction

from .models import Contribution, PayCeiling, RuleSet, TaxBracket

PACKS_DIR = Path(__file__).resolve().parent / "packs"


class PackError(Exception):
    pass


def _dec(value) -> Decimal:
    if isinstance(value, float):  # YAML a lu un nombre binaire : écrire les valeurs légales entre guillemets
        raise PackError(f"valeur numérique non quotée ({value!r}) : écrire les montants et taux en chaîne (\"0.05\")")
    return Decimal(str(value))


@transaction.atomic
def import_pack(country: str, directory: Path = PACKS_DIR) -> RuleSet:
    path = directory / country / "pack.yml"
    if not path.is_file():
        raise PackError(f"pack introuvable : {path}")
    pack = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    if pack.get("country") != country:
        raise PackError(f"country du fichier ({pack.get('country')}) != dossier ({country})")
    valid_from = pack.get("valid_from")
    if not isinstance(valid_from, date):
        raise PackError("valid_from absent : squelette sans valeurs, rien à importer")
    rules = pack.get("payroll_rules") or {}
    if not (rules.get("contributions") or rules.get("tax_brackets") or rules.get("ceilings")):
        raise PackError("payroll_rules vide : squelette sans valeurs, rien à importer")
    currency = pack.get("currency")
    if not currency:
        raise PackError("currency absente")

    existing = RuleSet.objects.filter(country_code=country, valid_from=valid_from).first()
    if existing and existing.status != "draft":
        raise PackError(f"{existing} existe et n'est plus brouillon : créer une NOUVELLE version (valid_from différent)")
    version = pack.get("version") or ((RuleSet.objects.filter(country_code=country).order_by("-version").values_list("version", flat=True).first() or 0) + 1)

    defaults = dict(
        version=version, currency_code=currency, status="draft", payroll_status="draft",
        source_url=rules.get("source_url"), rounding_mode=(pack.get("rounding") or {}).get("mode", "half_up"),
        rounding_scope=(pack.get("rounding") or {}).get("scope", "line"),
        payroll_parameters=pack.get("payroll_parameters") or {}, is_fictional=bool(pack.get("fictional")),
    )
    if existing:
        for key, value in defaults.items():
            setattr(existing, key, value)
        existing.save()
        existing.ceilings.all().delete()
        existing.contributions.all().delete()
        existing.brackets.all().delete()
        rule_set = existing
    else:
        rule_set = RuleSet.objects.create(country_code=country, valid_from=valid_from, **defaults)

    for c in rules.get("ceilings") or []:
        PayCeiling.objects.create(rule_set=rule_set, code=c["code"], amount=_dec(c["amount"]),
                                  period_unit=c.get("period_unit", "month"), source_ref=c.get("source_ref"))
    for c in rules.get("contributions") or []:
        Contribution.objects.create(
            rule_set=rule_set, code=c["code"], label=c["label"], payer=c["payer"], rate=_dec(c["rate"]),
            base_code=c["base_code"], ceiling_code=c.get("ceiling_code"),
            deductible_from_tax=bool(c.get("deductible_from_tax")), source_ref=c.get("source_ref"),
        )
    for b in rules.get("tax_brackets") or []:
        TaxBracket.objects.create(
            rule_set=rule_set, tax_code=b["tax_code"], lower_bound=_dec(b["lower_bound"]),
            upper_bound=None if b.get("upper_bound") is None else _dec(b["upper_bound"]), rate=_dec(b["rate"]),
            fixed_amount=_dec(b.get("fixed_amount", "0")), period_unit=b.get("period_unit", "month"),
            source_ref=b.get("source_ref"),
        )
    return rule_set
