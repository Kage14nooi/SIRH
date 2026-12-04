"""Jeux de règles : « ne jamais inventer » rendu exécutable. Valeurs de TEST uniquement."""
from datetime import date
from decimal import Decimal as Dec

import pytest
from django.db import IntegrityError, transaction

from apps.localization import services
from apps.localization.models import Contribution, ImmutableRuleSet, PayCeiling, RuleSet
from apps.localization.pack_import import PACKS_DIR, PackError, import_pack
from apps.localization.services import RuleSetIntegrityError, RuleSetNotValidatable, RuleSetUnavailable

from .conftest import build_rule_set


# ------------------------------------------------------------------ Import de packs

def test_fictional_pack_imports_as_a_draft_flagged_fictional(db):
    rs = import_pack("ZZ")
    assert rs.is_fictional and rs.status == "draft" and rs.payroll_status == "draft"
    assert (rs.contributions.count(), rs.brackets.count(), rs.ceilings.count()) == (2, 3, 1)
    assert import_pack("ZZ").id == rs.id  # réimport d'un brouillon : mise à jour, pas de doublon


def test_skeleton_packs_without_values_are_refused_with_a_clear_message(db):
    with pytest.raises(PackError, match="squelette"):
        import_pack("MG")  # les 61 packs actuels sont des squelettes sans aucune valeur légale


def test_unquoted_numbers_in_a_pack_are_refused(db, tmp_path):
    (tmp_path / "XB").mkdir()
    (tmp_path / "XB" / "pack.yml").write_text(
        "country: XB\nvalid_from: 2026-01-01\ncurrency: XTS\npayroll_rules:\n  contributions:\n"
        "    - {code: C, label: C, payer: employee, rate: 0.05, base_code: gross}\n", encoding="utf-8")
    with pytest.raises(PackError, match="quot"):
        import_pack("XB", tmp_path)


def test_an_import_can_never_produce_a_validated_rule_set(db):
    assert import_pack("ZZ").status != "validated"


# ------------------------------------------------------------------ Validation

def test_fictional_rule_set_can_never_be_validated(db, reviewer):
    rs = import_pack("ZZ")
    with pytest.raises(RuleSetNotValidatable, match="FICTIF"):
        services.validate_rule_set(rs, reviewer)
    # Même en forçant par SQL : la contrainte de base refuse.
    with pytest.raises(IntegrityError), transaction.atomic():
        RuleSet.objects.filter(pk=rs.pk).update(status="validated", payroll_status="validated", source_url="x",
                                                reviewed_by=reviewer, reviewed_at="2026-01-01T00:00:00Z")


def test_validation_requires_source_references_a_reviewer_and_sourced_status(db, reviewer):
    rs = build_rule_set("XA", validated=False)
    with pytest.raises(RuleSetNotValidatable, match="sourced"):
        services.validate_rule_set(rs, reviewer)  # pas encore « sourced »
    Contribution.objects.filter(rule_set=rs, code="EE").update(source_ref="")
    with pytest.raises(RuleSetNotValidatable, match="source_ref"):
        services.mark_sourced(rs)
    Contribution.objects.filter(rule_set=rs, code="EE").update(source_ref="TEST-FIXTURE")
    services.mark_sourced(rs)
    with pytest.raises(RuleSetNotValidatable, match="relecteur"):
        services.validate_rule_set(rs, None)


def test_missing_engine_parameter_is_an_error_not_a_default(db, reviewer):
    rs = build_rule_set("XA", validated=False)
    rs.payroll_parameters = {k: v for k, v in rs.payroll_parameters.items() if k != "currency_decimals"}
    rs.save()
    with pytest.raises(Exception, match="currency_decimals"):
        services.to_engine_data(rs)


def test_validated_rule_set_is_frozen(db, reviewer):
    rs = build_rule_set("XA", validated=True, reviewer=reviewer)
    assert rs.status == "validated" and len(rs.rules_checksum) == 64 and rs.reviewed_by == reviewer
    rs.currency_code = "USD"
    with pytest.raises(ImmutableRuleSet):
        rs.save()
    contribution = Contribution.objects.get(rule_set=rs, code="EE")
    contribution.rate = Dec("0.50")
    with pytest.raises(ImmutableRuleSet):
        contribution.save()
    with pytest.raises(ImmutableRuleSet):
        contribution.delete()
    with pytest.raises(ImmutableRuleSet):
        PayCeiling.objects.create(rule_set=rs, code="NEW", amount=Dec("1"), source_ref="x")


def test_tampering_with_a_validated_rule_set_is_detected_even_when_the_orm_guard_is_bypassed(db, reviewer):
    rs = build_rule_set("XA", validated=True, reviewer=reviewer)
    assert services.verify_integrity(rs)                      # intact
    Contribution.objects.filter(rule_set=rs, code="EE").update(rate=Dec("0.99"))  # contournement par UPDATE direct
    with pytest.raises(RuleSetIntegrityError):
        services.verify_integrity(RuleSet.objects.get(pk=rs.pk))


# ------------------------------------------------------------------ Résolution par date et par statut

def test_official_resolution_uses_only_validated_non_fictional_sets(db, reviewer):
    build_rule_set("XA", validated=False)                      # brouillon : exclu de la paie officielle
    with pytest.raises(RuleSetUnavailable):
        services.resolve_rule_set("XA", date(2026, 3, 1))
    assert services.resolve_rule_set("XA", date(2026, 3, 1), allow_unvalidated=True).status == "draft"
    import_pack("ZZ")
    with pytest.raises(RuleSetUnavailable):
        services.resolve_rule_set("ZZ", date(2026, 3, 1))     # fictif : jamais en officiel
    assert services.resolve_rule_set("ZZ", date(2026, 3, 1), allow_unvalidated=True).is_fictional


def test_resolution_picks_the_version_valid_on_the_date(db, reviewer):
    v1 = build_rule_set("XA", validated=True, reviewer=reviewer, version=1, valid_from=date(2026, 1, 1))
    RuleSet.objects.filter(pk=v1.pk).update(valid_to=date(2026, 6, 30))
    v2 = build_rule_set("XA", validated=True, reviewer=reviewer, version=2, valid_from=date(2026, 7, 1))
    assert services.resolve_rule_set("XA", date(2026, 3, 15)).version == 1
    assert services.resolve_rule_set("XA", date(2026, 7, 1)).version == 2
    with pytest.raises(RuleSetUnavailable):
        services.resolve_rule_set("XA", date(2025, 12, 31))
    v1.refresh_from_db()
    assert v2.valid_from > v1.valid_to


def test_deprecated_sets_are_never_resolved(db, reviewer):
    rs = build_rule_set("XA", validated=True, reviewer=reviewer)
    services.deprecate_rule_set(rs)                           # déprécier reste permis
    with pytest.raises(RuleSetUnavailable):
        services.resolve_rule_set("XA", date(2026, 3, 1), allow_unvalidated=True)
    rs.status = "validated"
    rs.payroll_status = "validated"
    with pytest.raises(ImmutableRuleSet):
        rs.save()                                              # mais on ne « ressuscite » pas un jeu déprécié
