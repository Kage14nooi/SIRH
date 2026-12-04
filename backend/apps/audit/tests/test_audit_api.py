from apps.accounts import permissions as perms
from apps.audit.permissions import AUDIT_READ
from apps.audit.models import AuditLog
from apps.core import relay


def test_audit_read_is_scoped_filtered_and_permissioned(make_company, make_user, grant, api):
    a, b, user = make_company(), make_company(), make_user()
    relay.relay_pending()
    grant(user, a, [])
    assert api(user, a).get("/api/v1/audit/").status_code == 403
    grant(user, a, [AUDIT_READ])
    r = api(user, a).get("/api/v1/audit/")
    assert r.status_code == 200 and r.data["count"] >= 2
    assert {x["action"] for x in r.data["results"]} >= {"company.created", "membership.created"}
    # Les événements de l'entreprise b n'apparaissent pas : un seul company.created chez a.
    assert api(user, a).get("/api/v1/audit/?action=company.created").data["count"] == 1
    assert AuditLog.objects.filter(action="company.created").count() == 2


def test_actions_are_audited_with_actor(make_company, api):
    company = make_company()
    client = api(company.owner, company)
    client.post("/api/v1/establishments/", {"code": "X", "name": "X"}, format="json")
    relay.relay_pending()
    row = AuditLog.objects.get(action="establishment.created")
    assert row.user_id == company.owner.id and row.company_id == company.id and row.request_id
