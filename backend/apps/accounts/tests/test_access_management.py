import pytest

from apps.accounts import permissions as perms
from apps.audit.permissions import AUDIT_READ
from apps.accounts.models import AccessRole, Membership


@pytest.fixture
def admin_ctx(make_company, api):
    company = make_company()
    return company, api(company.owner, company)


def test_permission_catalog(admin_ctx):
    _, client = admin_ctx
    codes = {p["code"] for p in client.get("/api/v1/permissions/").data}
    assert perms.ROLES_MANAGE in codes and AUDIT_READ in codes


def test_role_crud(admin_ctx):
    _, client = admin_ctx
    r = client.post("/api/v1/roles/", {"name": "RH junior", "permissions": [perms.ROLES_READ]}, format="json")
    assert r.status_code == 201 and r.data["permissions"] == [perms.ROLES_READ] and not r.data["is_system"]
    rid = r.data["id"]
    r = client.patch(f"/api/v1/roles/{rid}/", {"permissions": [AUDIT_READ], "name": "RH"}, format="json")
    assert r.data["name"] == "RH" and r.data["permissions"] == [AUDIT_READ]
    assert client.delete(f"/api/v1/roles/{rid}/").status_code == 204
    assert client.get(f"/api/v1/roles/{rid}/").status_code == 404


def test_role_validation(admin_ctx):
    _, client = admin_ctx
    bad = client.post("/api/v1/roles/", {"name": "X", "permissions": ["nope.nope.nope"]}, format="json")
    assert bad.data["code"] == "role.unknown_permission"
    client.post("/api/v1/roles/", {"name": "Dup", "permissions": []}, format="json")
    assert client.post("/api/v1/roles/", {"name": "Dup", "permissions": []}, format="json").data["code"] == "role.name_taken"


def test_system_roles_are_immutable(admin_ctx):
    company, client = admin_ctx
    rid = AccessRole.unscoped.get(company=company, name="Employé").id
    assert client.patch(f"/api/v1/roles/{rid}/", {"name": "Hack"}, format="json").status_code == 403
    assert client.delete(f"/api/v1/roles/{rid}/").status_code == 403


def test_role_in_use_cannot_be_deleted(admin_ctx):
    _, client = admin_ctx
    rid = client.post("/api/v1/roles/", {"name": "Tmp", "permissions": []}, format="json").data["id"]
    client.post("/api/v1/memberships/", {"email": "t@example.test", "role_id": rid}, format="json")
    assert client.delete(f"/api/v1/roles/{rid}/").data["code"] == "role.in_use"


def test_role_escalation_is_blocked(make_company, make_user, grant, api):
    company, user = make_company(), make_user()
    grant(user, company, [perms.ROLES_MANAGE, perms.ROLES_READ])
    r = api(user, company).post("/api/v1/roles/", {"name": "Super", "permissions": [AUDIT_READ]}, format="json")
    assert r.status_code == 403 and r.data["code"] == "access.escalation"


def test_roles_of_other_tenant_are_invisible(admin_ctx, make_company):
    _, client = admin_ctx
    other = make_company()
    rid = AccessRole.unscoped.get(company=other, name="Administrateur").id
    assert client.get(f"/api/v1/roles/{rid}/").status_code == 404
    assert client.patch(f"/api/v1/roles/{rid}/", {"name": "x"}, format="json").status_code == 404


def test_membership_lifecycle(admin_ctx):
    company, client = admin_ctx
    role = AccessRole.unscoped.get(company=company, name="Employé").id
    mid = client.post("/api/v1/memberships/", {"email": "e@example.test", "role_id": role}, format="json").data["id"]
    url = f"/api/v1/memberships/{mid}/"
    assert client.patch(url, {"status": "suspended"}, format="json").data["code"] == "membership.bad_transition"
    assert client.patch(url, {"status": "revoked"}, format="json").data["status"] == "revoked"
    assert client.patch(url, {"status": "active"}, format="json").data["code"] == "membership.bad_transition"


def test_cannot_modify_own_membership(admin_ctx):
    company, client = admin_ctx
    mine = Membership.unscoped.get(company=company, user=company.owner)
    r = client.patch(f"/api/v1/memberships/{mine.id}/", {"status": "revoked"}, format="json")
    assert r.status_code == 403 and r.data["code"] == "access.self"


def test_membership_of_other_tenant_is_404(admin_ctx, make_company):
    _, client = admin_ctx
    other = make_company()
    foreign = Membership.unscoped.get(company=other, user=other.owner)
    assert client.patch(f"/api/v1/memberships/{foreign.id}/", {"status": "revoked"}, format="json").status_code == 404


def test_revoked_user_loses_access_immediately(admin_ctx, make_user, api):
    company, client = admin_ctx
    user = make_user(email="gone@example.test")
    role = AccessRole.unscoped.get(company=company, name="Administrateur").id
    mid = client.post("/api/v1/memberships/", {"email": user.email, "role_id": role}, format="json").data["id"]
    victim = api(user, company)
    assert victim.get("/api/v1/establishments/").status_code == 200
    client.patch(f"/api/v1/memberships/{mid}/", {"status": "revoked"}, format="json")
    assert victim.get("/api/v1/establishments/").status_code == 403
