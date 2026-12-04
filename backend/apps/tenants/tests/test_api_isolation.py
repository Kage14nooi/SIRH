"""Permissions + isolation inter-tenants au niveau API."""
from apps.core.tenant_context import tenant_context
from apps.tenants import permissions as p
from apps.tenants.models import Establishment

URL = "/api/v1/establishments/"


def make_site(company, code):
    with tenant_context(company.id):
        return Establishment.objects.create(code=code, name=code)


def test_missing_company_header_is_rejected(make_user, api):
    assert api(make_user()).get(URL).status_code == 400


def test_non_member_cannot_select_company(make_user, make_company, api):
    company = make_company()
    r = api(make_user(), company).get(URL)
    assert r.status_code == 403 and r.json()["code"] == "tenant.forbidden"


def test_invalid_company_header_is_forbidden(make_user, api):
    client = api(make_user())
    client.credentials(HTTP_X_COMPANY_ID="pas-un-uuid")
    assert client.get(URL).status_code == 403


def test_member_without_permission_is_forbidden(make_user, make_company, grant, api):
    company, user = make_company(), make_user()
    grant(user, company, [])
    assert api(user, company).get(URL).status_code == 403


def test_read_permission_does_not_allow_create(make_user, make_company, grant, api):
    company, user = make_company(), make_user()
    grant(user, company, [p.ESTABLISHMENT_READ])
    client = api(user, company)
    assert client.get(URL).status_code == 200
    assert client.post(URL, {"code": "N", "name": "Nord"}, format="json").status_code == 403


def test_create_then_list(make_user, make_company, grant, api):
    company, user = make_company(), make_user()
    grant(user, company, [p.ESTABLISHMENT_READ, p.ESTABLISHMENT_CREATE])
    client = api(user, company)
    r = client.post(URL, {"code": "TNR", "name": "Antananarivo"}, format="json")
    assert r.status_code == 201
    assert [e["code"] for e in client.get(URL).data["results"]] == ["TNR"]
    assert client.post(URL, {"code": "TNR", "name": "Dup"}, format="json").status_code == 400


def test_user_never_sees_other_tenant_data(make_user, make_company, grant, api):
    a, b, user = make_company(), make_company(), make_user()
    grant(user, a, [p.ESTABLISHMENT_READ])
    site_b = make_site(b, "SECRET")
    client = api(user, a)
    assert all(row["code"] != "SECRET" for row in client.get(URL).data["results"])
    # IDOR : l'identifiant d'un autre tenant donne 404, pas 403 (pas de fuite d'existence).
    assert client.get(f"{URL}{site_b.public_id}/").status_code == 404


def test_member_of_a_cannot_target_b_even_with_a_permissions(make_user, make_company, grant, api):
    a, b, user = make_company(), make_company(), make_user()
    grant(user, a, [p.ESTABLISHMENT_READ])
    assert api(user, b).get(URL).status_code == 403


def test_revoked_membership_is_cut_immediately(make_user, make_company, grant, api):
    company, user = make_company(), make_user()
    membership = grant(user, company, [p.ESTABLISHMENT_READ])
    client = api(user, company)
    assert client.get(URL).status_code == 200
    membership.status = "revoked"
    membership.save()
    assert client.get(URL).status_code == 403


def test_current_company_endpoint(make_user, make_company, grant, api):
    company, user = make_company(name="Acme"), make_user()
    grant(user, company, [p.COMPANY_READ])
    r = api(user, company).get("/api/v1/company/")
    assert r.status_code == 200 and r.data["name"] == "Acme"
