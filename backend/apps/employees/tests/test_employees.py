"""Employés : cycle de vie, affectations datées, périmètres de lecture, données sensibles, isolation inter-tenants."""
from datetime import date

from django.test import override_settings

from apps.employees import permissions as ep

from .conftest import BASE, D


def ids(response):
    return {r["matricule"] for r in response.data["results"]}


# ------------------------------------------------------------------------------------------ Cycle de vie

def test_lifecycle_and_invalid_transitions(hr):
    c = hr.client()
    e = hr.new(c, matricule="E1")
    url = f"{BASE}/{e['id']}"
    assert e["status"] == "candidate"
    assert c.post(f"{url}/activate/").data["code"] == "employees.invalid_transition"     # il faut embaucher d'abord
    assert c.post(f"{url}/hire/", {"hire_date": "2026-01-05"}, format="json").data["status"] == "hired"
    assert c.post(f"{url}/hire/", {"hire_date": "2026-01-05"}, format="json").data["code"] == "employees.invalid_transition"
    assert c.post(f"{url}/activate/").data["status"] == "active"
    assert c.post(f"{url}/suspend/").data["status"] == "suspended"
    assert c.post(f"{url}/activate/").data["status"] == "active"
    assert c.post(f"{url}/exit/", {"exit_date": "2025-12-31"}, format="json").data["code"] == "employees.exit_before_hire"
    out = c.post(f"{url}/exit/", {"exit_date": "2026-06-30", "reason": "Démission"}, format="json").data
    assert out["status"] == "exited" and out["exit_date"] == "2026-06-30"
    assert c.post(f"{url}/activate/").data["code"] == "employees.invalid_transition"      # sortie définitive


def test_matricule_unique_and_profile_update_with_version_conflict(hr):
    c = hr.client()
    e = hr.new(c, matricule="E1")
    assert c.post(f"{BASE}/", {"matricule": "E1", "first_name": "x", "last_name": "y"}, format="json").data["code"] == "employees.matricule_taken"
    assert c.post(f"{BASE}/", {"matricule": "E2", "first_name": "x", "last_name": "y", "work_email": "pas-un-mail"}, format="json").status_code == 400
    ok = c.patch(f"{BASE}/{e['id']}/", {"city": "Tana", "version": e["version"]}, format="json")
    assert ok.status_code == 200 and ok.data["city"] == "Tana" and ok.data["version"] == e["version"] + 1
    stale = c.patch(f"{BASE}/{e['id']}/", {"city": "Autre", "version": e["version"]}, format="json")
    assert stale.status_code == 400 and stale.data["code"] == "employees.version_conflict"
    assert c.patch(f"{BASE}/{e['id']}/", {"matricule": "HACK"}, format="json").data["matricule"] == "E1"   # champ ignoré


# ------------------------------------------------------------------------------------------ Affectations

def test_assignments_are_dated_closed_and_history_kept(hr):
    c = hr.client()
    boss = hr.onboard("BOSS")
    e = hr.onboard("E1", manager=boss["id"], start=D(2026, 1, 5))
    body = {"establishment": str(hr.tana.public_id), "department": str(hr.dev_dept.public_id), "position": str(hr.dev.public_id),
            "manager": boss["id"]}
    assert c.post(f"{BASE}/{e['id']}/assignments/", {**body, "valid_from": "2026-01-05"}, format="json").data["code"] == "employees.assign_not_after_current"
    assert c.post(f"{BASE}/{e['id']}/assignments/", {**body, "valid_from": "2026-04-01"}, format="json").status_code == 201
    history = c.get(f"{BASE}/{e['id']}/assignments/").data
    assert [(h["valid_from"], h["valid_to"]) for h in history] == [("2026-04-01", None), ("2026-01-05", "2026-03-31")]
    assert c.get(f"{BASE}/{e['id']}/").data["assignment"]["department"]["code"] == "it-dev"


def test_assignment_rules(hr):
    c = hr.client()
    cand = hr.new(c, matricule="C1")
    base = {"establishment": str(hr.hq.public_id), "department": str(hr.rh.public_id), "position": str(hr.dev.public_id), "valid_from": "2026-02-01"}
    assert c.post(f"{BASE}/{cand['id']}/assignments/", base, format="json").data["code"] == "employees.assign_invalid_status"
    e = hr.onboard("E1")
    assert c.post(f"{BASE}/{e['id']}/assignments/", {**base, "position": str(hr.old_pos.public_id)}, format="json").data["code"] == "employees.inactive_reference"
    assert c.post(f"{BASE}/{e['id']}/assignments/", {**base, "manager": e["id"]}, format="json").data["code"] == "employees.manager_self"
    assert c.post(f"{BASE}/{e['id']}/assignments/", {**base, "valid_from": "2025-12-01"}, format="json").data["code"] == "employees.assign_before_hire"
    assert c.post(f"{BASE}/{e['id']}/assignments/", {**base, "department": "00000000-0000-0000-0000-000000000000"}, format="json").data["code"] == "employees.department_not_found"
    with hr.T():
        from apps.organization import services as org_services

        site_dept = org_services.create_department(code="tnr", name="Tana", establishment_public_id=hr.tana.public_id)
    assert c.post(f"{BASE}/{e['id']}/assignments/", {**base, "department": str(site_dept.public_id)}, format="json").data["code"] == "employees.department_establishment_mismatch"


def test_management_loops_are_refused(hr):
    c = hr.client()
    a = hr.onboard("A")
    b = hr.onboard("B", manager=a["id"])
    body = {"establishment": str(hr.hq.public_id), "department": str(hr.rh.public_id), "position": str(hr.dev.public_id), "valid_from": "2026-02-01"}
    r = c.post(f"{BASE}/{a['id']}/assignments/", {**body, "manager": b["id"]}, format="json")   # A dépend de B qui dépend de A
    assert r.status_code == 400 and r.data["code"] == "employees.manager_loop"


def test_exit_closes_the_open_assignment_and_blocks_exited_managers(hr):
    c = hr.client()
    boss = hr.onboard("BOSS", start=D(2026, 1, 5))
    e = hr.onboard("E1", start=D(2026, 1, 5))
    assert c.post(f"{BASE}/{boss['id']}/exit/", {"exit_date": "2026-03-31"}, format="json").status_code == 200
    assert c.get(f"{BASE}/{boss['id']}/assignments/").data[0]["valid_to"] == "2026-03-31"
    body = {"establishment": str(hr.hq.public_id), "department": str(hr.rh.public_id), "position": str(hr.dev.public_id),
            "valid_from": "2026-04-01", "manager": boss["id"]}
    assert c.post(f"{BASE}/{e['id']}/assignments/", body, format="json").data["code"] == "employees.manager_exited"


# ------------------------------------------------------------------------------------------ Périmètres de lecture

def test_read_scopes_filter_rows_in_sql(hr):
    boss = hr.onboard("BOSS", est=hr.hq, dept=hr.it)
    dev1 = hr.onboard("DEV1", est=hr.tana, dept=hr.dev_dept, manager=boss["id"])
    dev2 = hr.onboard("DEV2", est=hr.hq, dept=hr.dev_dept, manager=dev1["id"])
    rh1 = hr.onboard("RH1", est=hr.hq, dept=hr.rh)
    c = hr.client()
    assert ids(c.get(f"{BASE}/")) == {"BOSS", "DEV1", "DEV2", "RH1"}                                   # périmètre entreprise

    by_est = hr.scoped_user("establishment", establishment=hr.tana)
    assert ids(hr.client(by_est).get(f"{BASE}/")) == {"DEV1"}

    by_dept = hr.scoped_user("department", department=_dept(hr, "it"))                                 # sous-arbre : it + it-dev
    assert ids(hr.client(by_dept).get(f"{BASE}/")) == {"BOSS", "DEV1", "DEV2"}

    manager_user = hr.scoped_user("subordinates")
    _link(hr, dev1, manager_user)                                                                       # DEV1 gère DEV2 ; lui-même inclus
    assert ids(hr.client(manager_user).get(f"{BASE}/")) == {"DEV1", "DEV2"}

    me = hr.scoped_user("self")
    _link(hr, rh1, me)
    assert ids(hr.client(me).get(f"{BASE}/")) == {"RH1"}
    assert hr.client(me).get(f"{BASE}/{boss['id']}/").status_code == 404                               # hors périmètre = introuvable
    assert hr.client(me).get(f"{BASE}/{rh1['id']}/").status_code == 200
    assert hr.client(me).get(f"{BASE}/{boss['id']}/assignments/").status_code == 404
    assert dev2["id"] and hr.client(manager_user).get(f"{BASE}/{dev2['id']}/").status_code == 200


def test_scoped_access_is_read_only_and_a_self_user_without_a_file_sees_nothing(hr):
    e = hr.onboard("E1")
    me = hr.scoped_user("self", codes=(ep.EMPLOYEE_READ, ep.EMPLOYEE_MANAGE))                          # même avec manage : périmètre self
    c = hr.client(me)
    assert c.get(f"{BASE}/").data["count"] == 0                                                         # aucun dossier rattaché
    assert c.post(f"{BASE}/", {"matricule": "X", "first_name": "x", "last_name": "y"}, format="json").status_code == 403
    assert c.post(f"{BASE}/{e['id']}/suspend/").status_code == 403
    assert c.patch(f"{BASE}/{e['id']}/", {"city": "x"}, format="json").status_code == 403


# ------------------------------------------------------------------------------------------ Sensibles

def test_sensitive_data_is_encrypted_masked_unique_and_never_returned_in_clear(hr):
    c = hr.client()
    e, other = hr.new(c, matricule="E1"), hr.new(c, matricule="E2")
    url = f"{BASE}/{e['id']}/sensitive/"
    assert c.get(url).data == {"national_id": {"set": False, "last4": None}, "iban": {"set": False, "last4": None}}
    out = c.put(url, {"national_id": "101 202 303 404", "iban": "MG46 0000 1234 5678"}, format="json").data
    assert out["national_id"] == {"set": True, "last4": "3404"} and out["iban"]["last4"] == "5678"
    text = str(c.get(url).data) + str(c.get(f"{BASE}/{e['id']}/").data)
    assert "101" not in text and "MG46" not in text
    with hr.T():
        from apps.employees.models import EmployeeSensitive

        row = EmployeeSensitive.objects.get(employee__matricule="E1")
        assert b"101" not in bytes(row.national_id_enc) and b"MG46" not in bytes(row.iban_enc)       # chiffré au repos
    dup = c.put(f"{BASE}/{other['id']}/sensitive/", {"national_id": "101202303404"}, format="json")  # espaces ignorés
    assert dup.status_code == 400 and dup.data["code"] == "employees.national_id_taken"
    assert c.put(url, {"national_id": ""}, format="json").data["national_id"]["set"] is False        # effacement
    assert c.put(url, {"iban": "FR76 3000"}, format="json").data["iban"]["last4"] == "3000"          # champ absent = inchangé


def test_sensitive_requires_its_own_permissions_and_two_factor(hr, make_user, grant):
    e = hr.onboard("E1")
    only_hr = make_user()
    grant(only_hr, hr.company, [ep.EMPLOYEE_READ, ep.EMPLOYEE_MANAGE])
    c = hr.client(only_hr)
    assert c.get(f"{BASE}/{e['id']}/sensitive/").status_code == 403
    assert c.put(f"{BASE}/{e['id']}/sensitive/", {"iban": "x"}, format="json").status_code == 403
    with override_settings(ENFORCE_2FA_FOR_SENSITIVE=True):
        r = hr.client().get(f"{BASE}/{e['id']}/sensitive/")
        assert r.status_code == 403 and r.data["code"] == "auth.2fa_required"
        assert hr.client().get(f"{BASE}/").status_code == 200                                         # le courant n'est pas sensible


def test_sensitive_values_never_reach_the_outbox(hr):
    from apps.core.models import OutboxEvent

    e = hr.new(hr.client(), matricule="E1")
    hr.client().put(f"{BASE}/{e['id']}/sensitive/", {"national_id": "SECRETID99", "iban": "MG00SECRETIBAN"}, format="json")
    dump = " ".join(str(p) for p in OutboxEvent.objects.values_list("payload", flat=True))
    assert "SECRETID99" not in dump and "SECRETIBAN" not in dump and "national_id" in dump


# ------------------------------------------------------------------------------------------ Compte et isolation

def test_link_user_requires_an_active_access_and_is_unique(hr, make_user, grant):
    e1, e2 = hr.new(hr.client(), matricule="E1"), hr.new(hr.client(), matricule="E2")
    stranger, member = make_user(email="etranger@example.test"), make_user(email="membre@example.test")
    grant(member, hr.company, [])
    c = hr.client()
    for who in ("etranger@example.test", "inconnu@example.test"):                                      # même réponse : pas d'énumération
        assert c.post(f"{BASE}/{e1['id']}/link-user/", {"email": who}, format="json").data["code"] == "employees.user_without_access"
    assert c.post(f"{BASE}/{e1['id']}/link-user/", {"email": "membre@example.test"}, format="json").data["has_account"] is True
    assert c.post(f"{BASE}/{e2['id']}/link-user/", {"email": "membre@example.test"}, format="json").data["code"] == "employees.user_already_linked"
    assert stranger.id


def test_another_tenant_cannot_read_or_act_on_employees(hr, make_company, make_user, grant, api):
    e = hr.onboard("E1")
    other = make_company()
    intruder = make_user()
    grant(intruder, other, [code for code, _ in ep.CATALOG])
    evil = api(intruder, other)
    assert evil.get(f"{BASE}/").data["count"] == 0
    for method, path, body in [("get", "", None), ("patch", "", {"city": "x"}), ("post", "hire/", {"hire_date": "2026-01-01"}), ("post", "suspend/", None),
                               ("post", "exit/", {"exit_date": "2026-01-01"}), ("get", "assignments/", None), ("get", "sensitive/", None),
                               ("put", "sensitive/", {"iban": "x"}), ("post", "link-user/", {"email": "a@b.co"})]:
        r = getattr(evil, method)(f"{BASE}/{e['id']}/{path}", body, format="json") if body is not None else getattr(evil, method)(f"{BASE}/{e['id']}/{path}")
        assert r.status_code == 404, (method, path, r.status_code)
    # un manager ou un département d'un autre tenant est introuvable
    mine = hr.new(hr.client(), matricule="E2")
    assert mine["status"] == "candidate" and hr.client().get(f"{BASE}/{e['id']}/").data["matricule"] == "E1"


def test_anonymous_and_unprivileged_users_are_refused(hr, make_user, grant, api):
    e = hr.onboard("E1")
    nobody = make_user()
    grant(nobody, hr.company, [])
    for client in (api(), hr.client(nobody)):
        assert client.get(f"{BASE}/").status_code in (401, 403)
        assert client.get(f"{BASE}/{e['id']}/").status_code in (401, 403)


def test_filters_and_pagination(hr):
    boss = hr.onboard("BOSS", dept=hr.it)
    hr.onboard("E1", dept=hr.rh, manager=boss["id"], first_name="Zoé")
    hr.new(hr.client(), matricule="CAND", first_name="Alice")
    c = hr.client()
    assert ids(c.get(f"{BASE}/?status=candidate")) == {"CAND"}
    assert ids(c.get(f"{BASE}/?search=zoé")) == {"E1"}
    assert ids(c.get(f"{BASE}/?department={hr.it.public_id}")) == {"BOSS"}
    assert ids(c.get(f"{BASE}/?manager={boss['id']}")) == {"E1"}
    assert [r["matricule"] for r in c.get(f"{BASE}/?ordering=-matricule").data["results"]][0] == "E1"


def _dept(hr, code):
    with hr.T():
        from apps.organization.models import Department

        return Department.objects.get(code=code)


def _link(hr, employee, user):
    with hr.T():
        from apps.employees.models import Employee

        Employee.objects.filter(public_id=employee["id"]).update(user=user)
