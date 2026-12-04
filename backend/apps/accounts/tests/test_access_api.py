from apps.accounts import permissions as perms
from apps.audit.permissions import AUDIT_READ
from apps.core.tenant_context import tenant_context
from apps.tenants.models import Establishment


def test_roles_requires_permission(make_user, make_company, grant, api):
    company, user = make_company(), make_user()
    grant(user, company, [])
    assert api(user, company).get("/api/v1/roles/").status_code == 403


def test_roles_list_is_tenant_scoped(make_user, make_company, grant, api):
    a, b, user = make_company(), make_company(), make_user()
    grant(user, a, [perms.ROLES_READ])
    r = api(user, a).get("/api/v1/roles/")  # tableau non paginé : peu de rôles par entreprise
    assert r.status_code == 200
    names = [x["name"] for x in r.data]
    assert "Administrateur" in names and len(names) == len(set(names))
    admin = next(x for x in r.data if x["name"] == "Administrateur")
    assert AUDIT_READ in admin["permissions"]
    assert len(names) == 3  # Administrateur, Employé, + le rôle de test : aucun rôle de b


def test_memberships_filter_and_isolation(make_user, make_company, grant, api):
    a, b, user = make_company(), make_company(), make_user()
    grant(user, a, [perms.MEMBERSHIPS_READ])
    emails = {m["user_email"] for m in api(user, a).get("/api/v1/memberships/").data["results"]}
    assert b.owner.email not in emails and a.owner.email in emails
    r = api(user, a).get("/api/v1/memberships/?status=revoked")
    assert r.data["count"] == 0


def test_establishment_filter_search_and_page_size(make_user, make_company, grant, api):
    from apps.tenants import permissions as p

    company, user = make_company(), make_user()
    grant(user, company, [p.ESTABLISHMENT_READ])
    with tenant_context(company.id):
        for i in range(3):
            Establishment.objects.create(code=f"S{i}", name=f"Site {i}")
        Establishment.objects.create(code="HQ", name="Siège")
    client = api(user, company)
    assert client.get("/api/v1/establishments/?search=siè").data["count"] == 1
    r = client.get("/api/v1/establishments/?page_size=2&ordering=-code")
    assert len(r.data["results"]) == 2 and r.data["count"] == 4 and r.data["results"][0]["code"] == "S2"
    assert client.get("/api/v1/establishments/?page_size=1000").data["results"]  # plafonné


def test_openapi_schema_requires_auth_and_lists_endpoints(make_user, api):
    from rest_framework.test import APIClient

    assert APIClient().get("/api/v1/schema/").status_code in (401, 403)
    r = api(make_user()).get("/api/v1/schema/")
    assert r.status_code == 200
    body = r.content.decode()
    assert "/api/v1/establishments/" in body and "/api/v1/roles/" in body
