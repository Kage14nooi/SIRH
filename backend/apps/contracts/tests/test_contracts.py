"""Contrats : validations de dates, chevauchements, quatre yeux, rémunération datée, périmètres, isolation inter-tenants."""
from decimal import Decimal

from django.test import override_settings

from apps.contracts import permissions as cp
from apps.employees import permissions as ep

from .conftest import BASE, D


def test_types_catalogue_is_per_company_and_unique(ct):
    c = ct.client()
    assert {t["code"] for t in c.get(f"{BASE}/contract-types/").data["results"]} == {"CDI", "CDD"}
    assert c.post(f"{BASE}/contract-types/", {"code": "CDI", "label": "x"}, format="json").data["code"] == "contracts.type_code_taken"
    t = c.post(f"{BASE}/contract-types/", {"code": "STAGE", "label": "Stage", "is_fixed_term": True}, format="json").data
    assert c.patch(f"{BASE}/contract-types/{t['id']}/", {"is_active": False}, format="json").data["is_active"] is False
    e = ct.employee()
    r = c.post(f"{BASE}/contracts/", {"employee": str(e.public_id), "establishment": str(ct.hq.public_id), "contract_type": t["id"],
                                      "start_date": "2026-02-01", "end_date": "2026-06-30"}, format="json")
    assert r.data["code"] == "contracts.type_inactive"


def test_term_rules(ct):
    e, c = ct.employee(), ct.client()
    post = lambda **kw: c.post(f"{BASE}/contracts/", {"employee": str(e.public_id), "establishment": str(ct.hq.public_id),
                                                        "contract_type": str(kw.pop("t", ct.cdi).public_id), "start_date": "2026-01-05", **kw}, format="json")
    assert post(t=ct.cdd).data["code"] == "contracts.end_date_required"
    assert post(end_date="2026-12-31").data["code"] == "contracts.end_date_not_allowed"
    assert post(t=ct.cdd, end_date="2025-01-01").data["code"] == "contracts.dates_invalid"
    assert post(trial_end_date="2025-12-01").data["code"] == "contracts.trial_invalid"
    assert post(working_time_rate="0").data["code"] == "contracts.rate_invalid"
    assert post(working_time_rate="1.5").data["code"] == "contracts.rate_invalid"
    assert post(currency_code="mga").status_code == 400
    ok = post(working_time_rate="0.5").data
    assert ok["status"] == "draft" and ok["currency_code"] == "MGA" and ok["working_time_rate"] == "0.5000"   # devise de l'entreprise par défaut


def test_overlap_is_refused_unless_the_company_allows_concurrent_contracts(ct):
    e, c = ct.employee(), ct.client()
    ct.draft(e, ctype=ct.cdd, end_date="2026-06-30")
    body = lambda s, en=None: {"employee": str(e.public_id), "establishment": str(ct.hq.public_id), "contract_type": str((ct.cdd if en else ct.cdi).public_id),
                               "start_date": s, **({"end_date": en} if en else {})}
    assert c.post(f"{BASE}/contracts/", body("2026-06-30", "2026-12-31"), format="json").data["code"] == "contracts.overlap"   # bornes incluses
    assert c.post(f"{BASE}/contracts/", body("2026-07-01"), format="json").status_code == 201                                  # consécutif : permis
    other = ct.employee("E2")                                                                                                  # un autre employé n'est pas concerné
    ct.draft(other, ctype=ct.cdd, end_date="2026-06-30")
    from apps.tenants.models import Company

    Company.objects.filter(pk=ct.company.pk).update(allow_concurrent_contracts=True)
    assert c.post(f"{BASE}/contracts/", body("2026-03-01", "2026-04-01"), format="json").status_code == 201


def test_draft_edit_rules_and_version_conflict(ct):
    e, c = ct.employee(), ct.client()
    d = ct.draft(e)
    ok = c.patch(f"{BASE}/contracts/{d['id']}/", {"start_date": "2026-02-01", "version": d["version"]}, format="json")
    assert ok.status_code == 200 and ok.data["start_date"] == "2026-02-01" and ok.data["version"] == d["version"] + 1
    assert c.patch(f"{BASE}/contracts/{d['id']}/", {"start_date": "2026-03-01", "version": d["version"]}, format="json").data["code"] == "contracts.version_conflict"
    assert c.patch(f"{BASE}/contracts/{d['id']}/", {"end_date": "2027-01-01"}, format="json").data["code"] == "contracts.end_date_not_allowed"
    ct.salary(d["id"], start="2026-02-01")
    ct.client(ct.approver).post(f"{BASE}/contracts/{d['id']}/activate/")
    assert c.patch(f"{BASE}/contracts/{d['id']}/", {"start_date": "2026-03-01"}, format="json").data["code"] == "contracts.not_draft"


# ------------------------------------------------------------------------------------------ Activation

def test_activation_needs_another_person_a_salary_and_a_hired_employee(ct):
    e = ct.employee()
    d = ct.draft(e)
    url = f"{BASE}/contracts/{d['id']}/activate/"
    approver = ct.client(ct.approver)
    assert approver.post(url).data["code"] == "contracts.salary_required"
    ct.salary(d["id"])
    from apps.accounts.models import AccessRole, Membership, Permission, RolePermission  # le créateur reçoit AUSSI le droit d'approuver

    with ct.T():
        role = AccessRole.objects.create(company=ct.company, name="creator-approver")
        RolePermission.objects.create(role=role, permission=Permission.objects.get(code=cp.CONTRACT_APPROVE))
        Membership.objects.create(company=ct.company, user=ct.creator, role=role, status="active")
    r = ct.client().post(url)
    assert r.status_code == 400 and r.data["code"] == "contracts.separation_of_duties"                                          # même personne : refusé
    assert approver.post(url).data["status"] == "active"
    assert approver.post(url).data["code"] == "contracts.not_draft"
    cand = ct.employee("C1", hired=None)
    d2 = ct.draft(cand)
    ct.salary(d2["id"])
    assert approver.post(f"{BASE}/contracts/{d2['id']}/activate/").data["code"] == "contracts.employee_not_hired"
    early = ct.employee("E3", hired=D(2026, 3, 1))
    d3 = ct.draft(early, start_date="2026-01-05")
    ct.salary(d3["id"])
    assert approver.post(f"{BASE}/contracts/{d3['id']}/activate/").data["code"] == "contracts.start_before_hire"


def test_four_eyes_is_also_enforced_by_the_database(ct):
    import pytest
    from django.db import IntegrityError, transaction

    from apps.contracts.models import Contract

    d = ct.draft(ct.employee())
    with ct.T(), pytest.raises(IntegrityError), transaction.atomic():
        Contract.objects.filter(public_id=d["id"]).update(approved_by=ct.creator)


# ------------------------------------------------------------------------------------------ Rémunération

def test_salary_amendments_are_dated_exact_decimals_and_history_is_kept(ct):
    e, c = ct.employee(), ct.client()
    d = ct.draft(e)
    ct.salary(d["id"], "1000000.50")
    again = ct.salary(d["id"], "1100000")                                            # brouillon : remplace
    assert again.status_code == 201 and len(c.get(f"{BASE}/contracts/{d['id']}/salaries/").data) == 1
    ct.client(ct.approver).post(f"{BASE}/contracts/{d['id']}/activate/")
    assert ct.salary(d["id"], "1200000", start="2026-01-05").data["code"] == "contracts.salary_not_after_current"
    assert ct.salary(d["id"], "1200000.1234", start="2026-07-01", reason="Augmentation").status_code == 201
    assert ct.salary(d["id"], "-1", start="2026-08-01").status_code == 400
    assert ct.salary(d["id"], "1", unit="decade", start="2026-08-01").status_code == 400
    assert ct.salary(d["id"], "1", start="2025-01-01").data["code"] == "contracts.salary_outside_contract"
    rows = c.get(f"{BASE}/contracts/{d['id']}/salaries/").data
    assert [(r["base_amount"], r["valid_from"], r["valid_to"]) for r in rows] == [
        ("1200000.1234", "2026-07-01", None), ("1100000.0000", "2026-01-05", "2026-06-30")]
    assert Decimal(rows[0]["base_amount"]) == Decimal("1200000.1234")                  # aucun arrondi flottant


def test_salary_is_never_in_contract_payloads_or_the_outbox(ct):
    from apps.core.models import OutboxEvent

    a = ct.active(ct.employee())
    text = str(ct.client().get(f"{BASE}/contracts/{a['id']}/").data) + str(ct.client().get(f"{BASE}/contracts/").data)
    assert "1500000" not in text and "base_amount" not in text
    dump = " ".join(str(p) for p in OutboxEvent.objects.values_list("payload", flat=True))
    assert "1500000" not in dump and "salary_set" in " ".join(OutboxEvent.objects.values_list("event_type", flat=True))


def test_salary_permissions_and_two_factor(ct):
    a = ct.active(ct.employee())
    reader = ct.client(ct.reader)                                                      # contract.read seulement
    assert reader.get(f"{BASE}/contracts/{a['id']}/").status_code == 200
    assert reader.get(f"{BASE}/contracts/{a['id']}/salaries/").status_code == 403
    assert reader.post(f"{BASE}/contracts/{a['id']}/salaries/", {"base_amount": "1", "period_unit": "month", "valid_from": "2026-09-01"}, format="json").status_code == 403
    with override_settings(ENFORCE_2FA_FOR_SENSITIVE=True):
        r = ct.client().get(f"{BASE}/contracts/{a['id']}/salaries/")
        assert r.status_code == 403 and r.data["code"] == "auth.2fa_required"
        assert ct.client(ct.approver).post(f"{BASE}/contracts/{a['id']}/suspend/").status_code == 403    # approver n'a pas contract.manage
        assert ct.client().get(f"{BASE}/contracts/").status_code == 200


# ------------------------------------------------------------------------------------------ Vie du contrat

def test_suspend_resume_and_termination(ct):
    e = ct.employee()
    a = ct.active(e)
    c, url = ct.client(), f"{BASE}/contracts/{a['id']}"
    assert c.post(f"{url}/resume/").data["code"] == "contracts.invalid_transition"
    assert c.post(f"{url}/suspend/").data["status"] == "suspended"
    assert c.post(f"{url}/resume/").data["status"] == "active"
    ct.salary(a["id"], "1800000", start="2026-09-01")
    assert c.post(f"{url}/terminate/", {"termination_date": "2026-06-30", "reason": "x"}, format="json").data["code"] == "contracts.salary_after_termination"
    assert c.post(f"{url}/terminate/", {"termination_date": "2026-10-31", "reason": " "}, format="json").status_code == 400
    assert c.post(f"{url}/terminate/", {"termination_date": "2025-01-01", "reason": "x"}, format="json").data["code"] == "contracts.dates_invalid"
    out = c.post(f"{url}/terminate/", {"termination_date": "2026-10-31", "reason": "Démission"}, format="json").data
    assert out["status"] == "terminated" and out["end_date"] == "2026-10-31" and out["termination_reason"] == "Démission"
    assert c.get(f"{url}/salaries/").data[0]["valid_to"] == "2026-10-31"               # rémunération en vigueur close
    assert ct.salary(a["id"], "1", start="2026-11-01").data["code"] == "contracts.terminated"
    assert c.post(f"{url}/suspend/").data["code"] == "contracts.invalid_transition"


def test_fixed_term_cannot_be_terminated_after_its_end(ct):
    a = ct.active(ct.employee(), ctype=ct.cdd, end_date="2026-06-30")
    r = ct.client().post(f"{BASE}/contracts/{a['id']}/terminate/", {"termination_date": "2026-07-15", "reason": "x"}, format="json")
    assert r.data["code"] == "contracts.already_ended"


# ------------------------------------------------------------------------------------------ Lecture, périmètre, isolation

def test_read_scope_follows_the_employee_scope_and_self_service(ct):
    mine, theirs = ct.employee("E1"), ct.employee("E2")
    a1, a2 = ct.active(mine), ct.active(theirs)
    me = ct.scoped_user("self", codes=(cp.CONTRACT_READ, ep.EMPLOYEE_READ, cp.SALARY_READ))
    with ct.T():
        from apps.employees.models import Employee

        Employee.objects.filter(pk=mine.pk).update(user=me)
    c = ct.client(me)
    assert [r["id"] for r in c.get(f"{BASE}/contracts/").data["results"]] == [a1["id"]]
    assert c.get(f"{BASE}/contracts/{a2['id']}/").status_code == 404
    assert c.get(f"{BASE}/contracts/{a2['id']}/salaries/").status_code == 404
    assert c.get(f"{BASE}/contracts/{a1['id']}/salaries/").data[0]["base_amount"] == "1500000.0000"   # sa propre paie
    assert c.post(f"{BASE}/contracts/{a1['id']}/suspend/").status_code == 403


def test_another_tenant_cannot_read_or_act_on_contracts(ct, make_company, make_user, grant, api):
    a = ct.active(ct.employee())
    other = make_company()
    intruder = make_user()
    grant(intruder, other, [code for code, _ in cp.CATALOG] + [ep.EMPLOYEE_READ])
    evil = api(intruder, other)
    assert evil.get(f"{BASE}/contracts/").data["count"] == 0 and evil.get(f"{BASE}/contract-types/").data["count"] == 0
    for method, path, body in [("get", "", None), ("patch", "", {"start_date": "2026-02-01"}), ("post", "activate/", None), ("post", "suspend/", None),
                               ("post", "terminate/", {"termination_date": "2026-09-01", "reason": "x"}), ("get", "salaries/", None),
                               ("post", "salaries/", {"base_amount": "1", "period_unit": "month", "valid_from": "2026-09-01"})]:
        r = getattr(evil, method)(f"{BASE}/contracts/{a['id']}/{path}", body, format="json") if body is not None else getattr(evil, method)(f"{BASE}/contracts/{a['id']}/{path}")
        assert r.status_code == 404, (method, path, r.status_code)
    # employé, établissement et type d'un autre tenant : introuvables à la création
    e = ct.employee("E9")
    r = evil.post(f"{BASE}/contracts/", {"employee": str(e.public_id), "establishment": str(ct.hq.public_id), "contract_type": str(ct.cdi.public_id),
                                         "start_date": "2026-01-05"}, format="json")
    assert r.data["code"] == "contracts.employee_not_found"


def test_filters_and_anonymous_refusal(ct, api):
    e = ct.employee()
    a = ct.active(e, ctype=ct.cdd, end_date="2026-06-30")
    c = ct.client()
    assert c.get(f"{BASE}/contracts/?status=active").data["count"] == 1 and c.get(f"{BASE}/contracts/?status=draft").data["count"] == 0
    assert c.get(f"{BASE}/contracts/?active_on=2026-03-01").data["count"] == 1 and c.get(f"{BASE}/contracts/?active_on=2026-07-01").data["count"] == 0
    assert c.get(f"{BASE}/contracts/?employee={e.public_id}").data["count"] == 1
    assert api().get(f"{BASE}/contracts/{a['id']}/").status_code in (401, 403)
