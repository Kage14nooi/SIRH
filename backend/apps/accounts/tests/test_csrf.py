from rest_framework.test import APIClient


def test_public_post_requires_csrf_token(make_user):
    make_user(email="c@example.test", password="S3cret-pass-xyz")
    client = APIClient(enforce_csrf_checks=True)
    body = {"email": "c@example.test", "password": "S3cret-pass-xyz"}
    assert client.post("/api/v1/auth/login/", body, format="json").status_code == 403
    token = client.get("/api/v1/auth/csrf/").data["csrf_token"]
    r = client.post("/api/v1/auth/login/", body, format="json", HTTP_X_CSRFTOKEN=token)
    assert r.status_code == 200
