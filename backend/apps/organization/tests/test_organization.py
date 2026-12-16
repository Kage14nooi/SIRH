"""Organisation : arbre de départements, postes, permissions, isolation inter-tenants."""
import pytest

from apps.core.exceptions import DomainError
from apps.organization import permissions as op
from apps.organization import selectors, services

BASE = "/api/v1/organization"


def make_dept(c, code, **body):
    r = c.post(f"{BASE}/departments/", {"code": code, "name": code.title(), **body}, format="json")
    assert r.status_code == 201, r.data
    return r.data


def test_department_tree_create_move_and_cycle_refused(org):
    c = org.client()
    root = make_dept(c, "rh")
    child = make_dept(c, "paie", parent=root["id"])
    grand = make_dept(c, "paie-mg", parent=child["id"], establishment=str(org.establishment.public_id))
    assert grand["parent"] == child["id"] and grand["establishment"] == str(org.establishment.public_id)
    for new_parent in (grand["id"], child["id"]):  # sous un descendant ou sous lui-même
        r = c.patch(f"{BASE}/departments/{root['id'] if new_parent == grand['id'] else child['id']}/", {"parent": new_parent}, format="json")
        assert r.status_code == 400 and r.data["code"] == "organization.cycle"
    moved = c.patch(f"{BASE}/departments/{grand['id']}/", {"parent": None}, format="json")
    assert moved.status_code == 200 and moved.data["parent"] is None
    with org.T():
        from apps.organization.models import Department

        assert selectors.descendant_ids(Department.objects.get(public_id=root["id"]).id) == {
            Department.objects.get(public_id=root["id"]).id, Department.objects.get(public_id=child["id"]).id}


def test_codes_are_unique_per_company_and_validated(org, make_company):
    c = org.client()
    make_dept(c, "rh")
    dup = c.post(f"{BASE}/departments/", {"code": "rh", "name": "x"}, format="json")
    assert dup.status_code == 400 and dup.data["code"] == "organization.code_taken"
    assert c.post(f"{BASE}/departments/", {"code": "", "name": "x"}, format="json").status_code == 400
    assert c.post(f"{BASE}/departments/", {"code": "a", "name": "x", "parent": "00000000-0000-0000-0000-000000000000"}, format="json").data["code"] == "organization.parent_not_found"


def test_deactivation_rules(org):
    c = org.client()
    root = make_dept(c, "rh")
    child = make_dept(c, "paie", parent=root["id"])
    r = c.patch(f"{BASE}/departments/{root['id']}/", {"is_active": False}, format="json")
    assert r.status_code == 400 and r.data["code"] == "organization.has_active_children"
    assert c.patch(f"{BASE}/departments/{child['id']}/", {"is_active": False}, format="json").data["is_active"] is False
    assert c.patch(f"{BASE}/departments/{root['id']}/", {"is_active": False}, format="json").data["is_active"] is False
    assert c.patch(f"{BASE}/departments/{child['id']}/", {"is_active": True}, format="json").data["code"] == "organization.parent_inactive"
    assert c.post(f"{BASE}/departments/", {"code": "x", "name": "x", "parent": root["id"]}, format="json").data["code"] == "organization.parent_inactive"


def test_positions_crud_and_filters(org):
    c = org.client()
    p = c.post(f"{BASE}/positions/", {"code": "DEV", "title": "Développeur"}, format="json")
    assert p.status_code == 201
    assert c.post(f"{BASE}/positions/", {"code": "DEV", "title": "x"}, format="json").data["code"] == "organization.code_taken"
    assert c.patch(f"{BASE}/positions/{p.data['id']}/", {"title": "Dév. senior", "is_active": False}, format="json").data["title"] == "Dév. senior"
    assert c.get(f"{BASE}/positions/?is_active=false").data["count"] == 1
    assert c.get(f"{BASE}/positions/?search=zzz").data["count"] == 0


def test_permissions_read_only_and_anonymous(org, make_user, grant, api):
    c, reader = org.client(), org.client(org.reader)
    make_dept(c, "rh")
    assert reader.get(f"{BASE}/departments/").status_code == 200
    assert reader.post(f"{BASE}/departments/", {"code": "x", "name": "x"}, format="json").status_code == 403
    assert reader.post(f"{BASE}/positions/", {"code": "x", "title": "x"}, format="json").status_code == 403
    nobody = make_user()
    grant(nobody, org.company, [])
    assert org.client(nobody).get(f"{BASE}/departments/").status_code == 403
    assert api().get(f"{BASE}/departments/").status_code in (401, 403)


def test_another_tenant_sees_and_changes_nothing(org, make_company, make_user, grant, api):
    c = org.client()
    d, p = make_dept(c, "rh"), c.post(f"{BASE}/positions/", {"code": "DEV", "title": "x"}, format="json").data
    other = make_company()
    intruder = make_user()
    grant(intruder, other, [code for code, _ in op.CATALOG])
    evil = api(intruder, other)
    assert evil.get(f"{BASE}/departments/").data["count"] == 0 and evil.get(f"{BASE}/positions/").data["count"] == 0
    assert evil.get(f"{BASE}/departments/{d['id']}/").status_code == 404
    assert evil.patch(f"{BASE}/departments/{d['id']}/", {"name": "pirate"}, format="json").status_code == 404
    assert evil.patch(f"{BASE}/positions/{p['id']}/", {"title": "pirate"}, format="json").status_code == 404
    # un parent ou un établissement d'un autre tenant est introuvable, jamais rattaché
    assert evil.post(f"{BASE}/departments/", {"code": "z", "name": "z", "parent": d["id"]}, format="json").data["code"] == "organization.parent_not_found"
    assert evil.post(f"{BASE}/departments/", {"code": "z", "name": "z", "establishment": str(org.establishment.public_id)},
                     format="json").data["code"] == "organization.establishment_not_found"
    assert c.get(f"{BASE}/departments/{d['id']}/").data["name"] == "Rh"


def test_service_requires_a_tenant(db):
    from apps.core.tenant_context import TenantNotSet

    with pytest.raises(TenantNotSet):
        services.create_position(code="X", title="x")
