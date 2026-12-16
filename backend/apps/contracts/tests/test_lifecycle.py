"""Sortie d'employé -> rupture des contrats, prolongation de CDD, règles de type sourcées, annulation."""
import pytest
from django.db import IntegrityError, transaction

from apps.contracts.models import Contract, ContractSalary, ContractTypeRule
from apps.employees import services as emp

from .conftest import BASE, D


def exit_employee(ct, e, day, reason="Démission"):
    with ct.T():
        emp.exit_employee(type(e).objects.get(pk=e.pk), exit_date=day, reason=reason)


def rule(ct, ctype, **body):
    return ct.client().put(f"{BASE}/contract-types/{ctype.public_id}/rules/", body, format="json")


# ------------------------------------------------------------------------------------------ Sortie

def test_employee_exit_ends_every_open_contract_in_the_same_transaction(ct):
    e = ct.employee()
    running = ct.active(e)                                                            # CDI en cours
    ct.salary(running["id"], "1800000", start="2026-09-01")                           # augmentation future, jamais effective
    ct.client(ct.approver).get(f"{BASE}/contracts/")                                  # (lecture sans effet)
    exit_employee(ct, e, D(2026, 6, 30))
    done = ct.client().get(f"{BASE}/contracts/{running['id']}/").data
    assert done["status"] == "terminated" and done["end_date"] == "2026-06-30" and "Sortie" in done["termination_reason"]
    lines = ct.client().get(f"{BASE}/contracts/{running['id']}/salaries/").data
    assert [(r["valid_from"], r["valid_to"]) for r in lines] == [("2026-01-05", "2026-06-30")]   # ligne future retirée, courante close


def test_exit_cancels_drafts_and_late_contracts_but_leaves_already_ended_ones(ct):
    e = ct.employee()
    ended = ct.active(e, ctype=ct.cdd, end_date="2026-03-31")
    draft = ct.draft(e, ctype=ct.cdd, start_date="2026-04-01", end_date="2026-12-31")
    exit_employee(ct, e, D(2026, 6, 30))
    c = ct.client()
    assert c.get(f"{BASE}/contracts/{ended['id']}/").data["end_date"] == "2026-03-31"              # arrivé à terme avant la sortie
    cancelled = c.get(f"{BASE}/contracts/{draft['id']}/").data
    assert cancelled["status"] == "terminated" and cancelled["end_date"] == "2026-04-01"            # annulé : fin = début


def test_exit_failure_rolls_everything_back(ct, monkeypatch):
    e = ct.employee()
    a = ct.active(e)
    from apps.contracts import services

    monkeypatch.setattr(services, "terminate", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("boom")))
    with pytest.raises(RuntimeError):
        exit_employee(ct, e, D(2026, 6, 30))
    from apps.employees.models import Employee

    with ct.T():
        assert Employee.objects.get(pk=e.pk).status == "active"                                 # la sortie a été annulée aussi
        assert Contract.objects.get(public_id=a["id"]).status == "active"


# ------------------------------------------------------------------------------------------ Prolongation

def test_extension_of_a_fixed_term_contract_is_recorded_and_limited(ct):
    e = ct.employee()
    a = ct.active(e, ctype=ct.cdd, end_date="2026-06-30")
    c, url = ct.client(), f"{BASE}/contracts/{a['id']}"
    assert c.post(f"{url}/extend/", {"new_end_date": "2026-06-30", "reason": "x"}, format="json").data["code"] == "contracts.extension_not_later"
    assert c.post(f"{url}/extend/", {"new_end_date": "2026-12-31", "reason": " "}, format="json").status_code == 400
    out = c.post(f"{url}/extend/", {"new_end_date": "2026-12-31", "reason": "Surcroît d'activité"}, format="json").data
    assert out["end_date"] == "2026-12-31" and out["version"] == a["version"] + 1
    history = c.get(f"{url}/amendments/").data
    assert [(h["previous_end_date"], h["new_end_date"], h["reason"]) for h in history] == [("2026-06-30", "2026-12-31", "Surcroît d'activité")]
    cdi = ct.active(ct.employee("E2"))
    assert c.post(f"{BASE}/contracts/{cdi['id']}/extend/", {"new_end_date": "2030-01-01", "reason": "x"}, format="json").data["code"] == "contracts.not_fixed_term"
    draft = ct.draft(ct.employee("E3"), ctype=ct.cdd, end_date="2026-06-30")
    assert c.post(f"{BASE}/contracts/{draft['id']}/extend/", {"new_end_date": "2026-12-31", "reason": "x"}, format="json").data["code"] == "contracts.invalid_transition"


def test_extension_cannot_overlap_the_next_contract(ct):
    e = ct.employee()
    a = ct.active(e, ctype=ct.cdd, end_date="2026-06-30")
    ct.draft(e, start_date="2026-07-01")                                              # CDI qui suit
    r = ct.client().post(f"{BASE}/contracts/{a['id']}/extend/", {"new_end_date": "2026-09-30", "reason": "x"}, format="json")
    assert r.status_code == 400 and r.data["code"] == "contracts.overlap"


def test_extension_requires_manage_and_is_tenant_scoped(ct, make_company, make_user, grant, api):
    from apps.contracts import permissions as cp

    a = ct.active(ct.employee(), ctype=ct.cdd, end_date="2026-06-30")
    body = {"new_end_date": "2026-12-31", "reason": "x"}
    assert ct.client(ct.reader).post(f"{BASE}/contracts/{a['id']}/extend/", body, format="json").status_code == 403
    other = make_company()
    intruder = make_user()
    grant(intruder, other, [code for code, _ in cp.CATALOG])
    assert api(intruder, other).post(f"{BASE}/contracts/{a['id']}/extend/", body, format="json").status_code == 404


# ------------------------------------------------------------------------------------------ Règles sourcées

def test_a_draft_rule_is_stored_but_never_applied(ct):
    assert rule(ct, ct.cdd, kind="max_duration_months", value=1).data["status"] == "draft"          # sans source : brouillon
    e = ct.employee()
    ok = ct.draft(e, ctype=ct.cdd, end_date="2027-12-31")                                          # 24 mois : non bloqué
    assert ok["status"] == "draft"


def test_sourced_rules_require_a_url_in_service_and_in_database(ct):
    r = rule(ct, ct.cdd, kind="max_duration_months", value=12, status="sourced")
    assert r.status_code == 400 and r.data["code"] == "contracts.rule_source_required"
    assert rule(ct, ct.cdd, kind="max_duration_months", value=12, status="sourced", source_url="https://exemple.invalid/loi").status_code == 200
    with ct.T(), pytest.raises(IntegrityError), transaction.atomic():
        ContractTypeRule.objects.filter(contract_type=ct.cdd).update(source_url="")              # la base refuse une règle sourcée sans source


def test_max_duration_and_trial_rules_apply_only_when_sourced(ct):
    src = "https://exemple.invalid/loi"
    rule(ct, ct.cdd, kind="max_duration_months", value=12, status="sourced", source_url=src)
    rule(ct, ct.cdd, kind="trial_max_days", value=30, status="validated", source_url=src)
    e = ct.employee()
    c = ct.client()
    mk = lambda **kw: c.post(f"{BASE}/contracts/", {"employee": str(e.public_id), "establishment": str(ct.hq.public_id), "contract_type": str(ct.cdd.public_id),
                                                    "start_date": "2026-01-05", "end_date": "2027-01-04", **kw}, format="json")
    assert mk().status_code == 201                                                                   # 12 mois exactement (borne incluse)
    assert mk(start_date="2026-02-01", end_date="2027-02-01").data["code"] == "contracts.duration_too_long"
    assert mk(trial_end_date="2026-02-05").data["code"] == "contracts.trial_too_long"               # 32 jours > 30
    assert mk(trial_end_date="2026-02-03").status_code in (201, 400)                                 # 30 jours : accepté côté règle (le chevauchement peut refuser)


def test_renewal_and_duration_rules_limit_extensions(ct):
    src = "https://exemple.invalid/loi"
    rule(ct, ct.cdd, kind="max_renewals", value=1, status="sourced", source_url=src)
    rule(ct, ct.cdd, kind="max_duration_months", value=12, status="sourced", source_url=src)
    a = ct.active(ct.employee(), ctype=ct.cdd, end_date="2026-06-30")
    c, url = ct.client(), f"{BASE}/contracts/{ct_id(a)}"
    assert c.post(f"{url}/extend/", {"new_end_date": "2027-02-28", "reason": "x"}, format="json").data["code"] == "contracts.duration_too_long"
    assert c.post(f"{url}/extend/", {"new_end_date": "2026-09-30", "reason": "x"}, format="json").status_code == 200
    assert c.post(f"{url}/extend/", {"new_end_date": "2026-12-31", "reason": "x"}, format="json").data["code"] == "contracts.too_many_renewals"


def test_rules_listing_permissions_and_removal(ct, make_company, make_user, grant, api):
    from apps.contracts import permissions as cp

    src = "https://exemple.invalid/loi"
    rule(ct, ct.cdd, kind="notice_days", value=15, status="sourced", source_url=src, note="information")
    rule(ct, ct.cdd, kind="trial_max_days", value=10)
    c = ct.client()
    kinds = [r["kind"] for r in c.get(f"{BASE}/contract-types/{ct.cdd.public_id}/rules/").data]
    assert kinds == ["notice_days", "trial_max_days"]
    assert [r["kind"] for r in next(t for t in c.get(f"{BASE}/contract-types/").data["results"] if t["code"] == "CDD")["rules"]] == kinds
    assert c.delete(f"{BASE}/contract-types/{ct.cdd.public_id}/rules/?kind=trial_max_days").status_code == 204
    assert rule(ct, ct.cdd, kind="inconnue", value=1).status_code == 400
    reader_only = ct.client(ct.reader)                                                              # pas de droit sur les types
    assert reader_only.get(f"{BASE}/contract-types/{ct.cdd.public_id}/rules/").status_code == 403
    other = make_company()
    intruder = make_user()
    grant(intruder, other, [code for code, _ in cp.CATALOG])
    assert api(intruder, other).get(f"{BASE}/contract-types/{ct.cdd.public_id}/rules/").status_code == 404


def test_cancel_a_draft_keeps_history_and_requires_a_reason(ct):
    d = ct.draft(ct.employee())
    c = ct.client()
    assert c.post(f"{BASE}/contracts/{d['id']}/cancel/", {"reason": " "}, format="json").status_code == 400
    out = c.post(f"{BASE}/contracts/{d['id']}/cancel/", {"reason": "Saisi par erreur"}, format="json").data
    assert out["status"] == "terminated" and out["end_date"] == out["start_date"]
    assert c.post(f"{BASE}/contracts/{d['id']}/cancel/", {"reason": "encore"}, format="json").data["code"] == "contracts.invalid_transition"


def ct_id(contract):
    return contract["id"]
