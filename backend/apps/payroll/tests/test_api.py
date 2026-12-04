"""API de la paie : permissions, isolation inter-tenants, idempotence, séparation des tâches. Valeurs de TEST."""
import pytest

from apps.payroll import permissions as pp

from .conftest import emp

BASE = "/api/v1/payroll"


def key(n):
    return {"HTTP_IDEMPOTENCY_KEY": f"api-key-{n:04d}-abcdefgh"}


@pytest.fixture
def clients(pay, api):
    return type("C", (), {"prep": api(pay.prep, pay.company), "approver": api(pay.approver, pay.company), "payer": api(pay.payer, pay.company)})


def create_run(clients, n=1, month="01", simulation=False):
    last = {"01": 31, "02": 28}[month]
    p = clients.prep.post(f"{BASE}/periods/", {"start_date": f"2026-{month}-01", "end_date": f"2026-{month}-{last}"}, format="json")
    assert p.status_code == 201, p.data
    r = clients.prep.post(f"{BASE}/runs/", {"period": p.data["id"], "is_simulation": simulation}, format="json", **key(n))
    assert r.status_code == 201, r.data
    return p.data["id"], r.data["id"]


INPUTS = {"employees": [{"employee_ref": 1, "base_salary": "1000", "working_days": "20"},
                        {"employee_ref": 2, "base_salary": "2000", "working_days": "20", "unpaid_absence_days": "1"}]}


def advance_to_review(clients, run):
    assert clients.prep.put(f"{BASE}/runs/{run}/inputs/", INPUTS, format="json").status_code == 200
    assert clients.prep.post(f"{BASE}/runs/{run}/calculate/").data["status"] == "calculated"
    assert clients.prep.post(f"{BASE}/runs/{run}/submit/").data["status"] == "in_review"


def test_full_flow_through_the_api_with_three_distinct_people(pay, clients):
    _, run = create_run(clients)
    advance_to_review(clients, run)
    assert clients.approver.post(f"{BASE}/runs/{run}/approve/").data["status"] == "approved"
    paid = clients.payer.post(f"{BASE}/runs/{run}/pay/", {"reference": "VIR-API-1"}, format="json", **key(2))
    assert paid.status_code == 200 and paid.data["status"] == "paid"
    assert clients.payer.post(f"{BASE}/runs/{run}/close/").data["status"] == "closed"
    slips = clients.approver.get(f"{BASE}/runs/{run}/payslips/").data["results"]
    assert [s["employee_ref"] for s in slips] == [1, 2]
    detail = clients.approver.get(f"{BASE}/payslips/{slips[0]['id']}/").data
    assert detail["net_amount"] == "914.0000" and any(ln["rule_ref"] == "contribution:EE@XA/v1" for ln in detail["lines"])
    assert detail["run"] == run


def test_idempotency_key_is_required_and_replays_are_safe(pay, clients):
    p, run = create_run(clients, n=7)
    assert clients.prep.post(f"{BASE}/runs/", {"period": p}, format="json").data["code"] == "payroll.idempotency_key_required"
    assert clients.prep.post(f"{BASE}/runs/", {"period": p}, format="json", HTTP_IDEMPOTENCY_KEY="court").status_code == 400
    replay = clients.prep.post(f"{BASE}/runs/", {"period": p, "is_simulation": False}, format="json", **key(7))
    assert replay.status_code == 200 and replay.data["id"] == run
    other = clients.prep.post(f"{BASE}/runs/", {"period": p, "is_simulation": True}, format="json", **key(7))
    assert other.status_code == 409 and other.data["code"] == "payroll.idempotency_conflict"


def test_payment_replay_does_not_pay_twice(pay, clients):
    _, run = create_run(clients)
    advance_to_review(clients, run)
    clients.approver.post(f"{BASE}/runs/{run}/approve/")
    a = clients.payer.post(f"{BASE}/runs/{run}/pay/", {"reference": "V1"}, format="json", **key(3))
    b = clients.payer.post(f"{BASE}/runs/{run}/pay/", {"reference": "V1"}, format="json", **key(3))
    assert a.status_code == b.status_code == 200
    from apps.core.tenant_context import tenant_context
    from apps.payroll.models import PayrollPayment
    with tenant_context(pay.company.id):
        assert PayrollPayment.objects.count() == 1


# ------------------------------------------------------------------ Permissions

@pytest.mark.parametrize("method,path,body", [
    ("get", "/periods/", None), ("post", "/periods/", {"start_date": "2026-01-01", "end_date": "2026-01-31"}),
    ("get", "/runs/", None), ("post", "/runs/", {"period": "00000000-0000-0000-0000-000000000000"}),
    ("get", "/rule-sets/", None), ("post", "/regularizations/", {}),
])
def test_user_without_payroll_permissions_is_refused_everywhere(pay, make_user, grant, api, method, path, body):
    user = make_user()
    grant(user, pay.company, [])
    r = getattr(api(user, pay.company), method)(f"{BASE}{path}", body, format="json", **key(9)) if body is not None else getattr(api(user, pay.company), method)(f"{BASE}{path}")
    assert r.status_code == 403


def test_each_lifecycle_action_requires_its_own_permission(pay, clients, api, make_user, grant):
    _, run = create_run(clients)
    advance_to_review(clients, run)
    # le préparateur n'a PAS la permission d'approuver, d'exécuter le paiement ni de clôturer
    assert clients.prep.post(f"{BASE}/runs/{run}/approve/").status_code == 403
    assert clients.prep.post(f"{BASE}/runs/{run}/reject/", {"reason": "x"}, format="json").status_code == 403
    assert clients.prep.post(f"{BASE}/runs/{run}/pay/", {"reference": "x"}, format="json", **key(4)).status_code == 403
    assert clients.prep.post(f"{BASE}/runs/{run}/close/").status_code == 403
    # l'approbateur ne prépare pas ; le payeur n'approuve pas
    assert clients.approver.post(f"{BASE}/runs/{run}/calculate/").status_code == 403
    assert clients.payer.post(f"{BASE}/runs/{run}/approve/").status_code == 403
    assert clients.approver.post(f"{BASE}/runs/{run}/pay/", {"reference": "x"}, format="json", **key(5)).status_code == 403


def test_sensitive_reads_have_their_own_permissions(pay, clients):
    _, run = create_run(clients)
    advance_to_review(clients, run)
    assert clients.payer.get(f"{BASE}/runs/{run}/payslips/").status_code == 403           # pas payroll.payslip.read
    assert clients.approver.get(f"{BASE}/runs/{run}/employees/1/calculations/").status_code == 403  # pas calculation.read
    assert clients.approver.get(f"{BASE}/runs/{run}/inputs/").status_code == 403           # salaires bruts : sensible
    assert clients.prep.get(f"{BASE}/runs/{run}/employees/1/calculations/").status_code == 200


def test_separation_of_duties_holds_even_if_one_person_holds_every_permission(pay, grant, api):
    boss = pay.prep
    grant(boss, pay.company, [pp.RUN_APPROVE, pp.RUN_PAY, pp.RUN_CLOSE])
    c = api(boss, pay.company)
    _, run = create_run(type("C", (), {"prep": c}))
    c.put(f"{BASE}/runs/{run}/inputs/", INPUTS, format="json")
    c.post(f"{BASE}/runs/{run}/calculate/")
    c.post(f"{BASE}/runs/{run}/submit/")
    r = c.post(f"{BASE}/runs/{run}/approve/")
    assert r.status_code == 403 and r.data["code"] == "payroll.separation_of_duties"
    assert c.get(f"{BASE}/runs/{run}/").data["status"] == "in_review"


# ------------------------------------------------------------------ Isolation inter-tenants (BOLA)

def test_another_tenant_cannot_see_or_act_on_a_run_or_payslip(pay, clients, make_company, make_user, grant, api):
    _, run = create_run(clients)
    advance_to_review(clients, run)
    slip = clients.approver.get(f"{BASE}/runs/{run}/payslips/").data["results"][0]["id"]

    other_company = make_company(country="XA", currency="XTS")
    intruder = make_user()
    grant(intruder, other_company, [getattr(pp, n) for n in dir(pp) if n.isupper() and isinstance(getattr(pp, n), str)])
    evil = api(intruder, other_company)
    assert evil.get(f"{BASE}/runs/{run}/").status_code == 404
    assert evil.get(f"{BASE}/payslips/{slip}/").status_code == 404
    assert evil.get(f"{BASE}/runs/{run}/payslips/").status_code == 404
    assert evil.get(f"{BASE}/runs/{run}/employees/1/calculations/").status_code == 404
    for action in ("calculate", "submit", "approve", "close"):
        assert evil.post(f"{BASE}/runs/{run}/{action}/").status_code == 404
    assert evil.get(f"{BASE}/runs/").data["count"] == 0


def test_cannot_use_another_tenants_period_or_original_line(pay, clients, make_company, make_user, grant, api):
    p, _ = create_run(clients)
    other = make_company(country="XA", currency="XTS")
    user = make_user()
    grant(user, other, [pp.RUN_PREPARE, pp.RUN_READ, pp.PERIOD_MANAGE])
    r = api(user, other).post(f"{BASE}/runs/", {"period": p}, format="json", **key(11))
    assert r.status_code == 400 and r.data["code"] == "payroll.period_not_found"


# ------------------------------------------------------------------ Validation

def test_input_validation_errors(pay, clients):
    _, run = create_run(clients)
    url = f"{BASE}/runs/{run}/inputs/"
    bad_category = {"employees": [{"employee_ref": 1, "base_salary": "1000", "working_days": "20",
                                   "elements": [{"code": "X", "label": "X", "category": "base_salary", "kind": "fixed_amount", "amount": "1"}]}]}
    assert clients.prep.put(url, bad_category, format="json").status_code == 400
    assert clients.prep.put(url, {"employees": [{"employee_ref": 1, "base_salary": "abc", "working_days": "20"}]}, format="json").status_code == 400
    assert clients.prep.put(url, {"employees": []}, format="json").status_code == 400
    unknown_tier = {"employees": [{"employee_ref": 1, "base_salary": "1000", "working_days": "20", "standard_hours": "160",
                                   "overtime": [{"tier": "T9", "hours": "2"}]}]}
    r = clients.prep.put(url, unknown_tier, format="json")
    assert r.status_code == 422 and r.data["code"] == "payroll.calculation_failed" and "palier" in str(r.data["details"])


def test_calculation_errors_are_reported_per_employee(pay, clients):
    _, run = create_run(clients)
    inputs = {"employees": [{"employee_ref": 1, "base_salary": "1000", "working_days": "20"},
                            {"employee_ref": 2, "base_salary": "100", "working_days": "20",
                             "elements": [{"code": "LOAN", "label": "Prêt", "category": "deduction", "kind": "fixed_amount", "amount": "5000"}]}]}
    assert clients.prep.put(f"{BASE}/runs/{run}/inputs/", inputs, format="json").status_code == 200
    r = clients.prep.post(f"{BASE}/runs/{run}/calculate/")
    assert r.status_code == 422 and set(r.data["details"]) == {"2"}
    assert clients.prep.get(f"{BASE}/runs/{run}/payslips/").data["count"] == 0
    assert clients.prep.get(f"{BASE}/runs/{run}/").data["error_summary"]


def test_invalid_state_changes_return_409(pay, clients):
    _, run = create_run(clients)
    assert clients.prep.post(f"{BASE}/runs/{run}/submit/").status_code == 409        # pas encore calculé
    assert clients.approver.post(f"{BASE}/runs/{run}/approve/").status_code == 409   # pas en revue


def test_simulation_with_fictional_rules_is_labelled_in_the_response(db, make_company, make_user, grant, api):
    from apps.localization.pack_import import import_pack

    import_pack("ZZ")
    company = make_company(country="ZZ", currency="XTS")
    user = make_user()
    grant(user, company, [pp.RUN_PREPARE, pp.RUN_READ, pp.PERIOD_MANAGE])
    c = api(user, company)
    p = c.post(f"{BASE}/periods/", {"start_date": "2026-01-01", "end_date": "2026-01-31"}, format="json").data["id"]
    official = c.post(f"{BASE}/runs/", {"period": p, "is_simulation": False}, format="json", **key(20))
    assert official.status_code == 422 and official.data["code"] == "payroll.rules_unavailable"
    sim = c.post(f"{BASE}/runs/", {"period": p, "is_simulation": True}, format="json", **key(21))
    assert sim.status_code == 201 and sim.data["fictional_rules"] is True and sim.data["is_simulation"] is True


def test_rule_sets_endpoint_exposes_metadata_only(pay, clients):
    rows = clients.prep.get(f"{BASE}/rule-sets/").data["results"]
    assert rows and {"country_code", "version", "status", "is_fictional"} <= set(rows[0])
    assert not any(k in rows[0] for k in ("contributions", "brackets", "payroll_parameters", "rules_checksum"))
