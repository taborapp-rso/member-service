import httpx

from app.domain.models import normalize_name
from tests.conftest import ADMIN, ISSUER, auth

ADMIN_BASE = ISSUER.replace("/realms/", "/admin/realms/")


def mock_keycloak_role_assignment(router, sub: str):
    router.post(f"{ISSUER}/protocol/openid-connect/token").respond(
        json={"access_token": "svc-token", "expires_in": 60}
    )
    base = f"{ADMIN_BASE}/users/{sub}/role-mappings/realm"
    router.get(base).respond(json=[])
    router.get(f"{base}/available").respond(json=[{"id": "r1", "name": "clan"}])
    return router.post(base).respond(status_code=204)


def test_normalize_name_ignores_case_and_diacritics():
    assert normalize_name("  Žiga   ČUŠ ") == normalize_name("ziga cus")


async def test_health_endpoints(client):
    assert (await client.get("/health/live")).status_code == 200
    ready = await client.get("/health/ready")
    assert ready.status_code == 200
    assert ready.json()["checks"]["database"] == "ok"


async def test_requires_token(client):
    resp = await client.get("/api/members/me")
    assert resp.status_code == 401
    assert resp.json()["error"]["code"] == "unauthorized"


async def test_rejects_wrong_audience(client):
    resp = await client.get("/api/members/me", headers=auth(audience="other-api"))
    assert resp.status_code == 401


async def test_create_profile_unknown_person_needs_review(client):
    resp = await client.post("/api/members/me", json={"phone": "040 111 222"}, headers=auth())
    assert resp.status_code == 201
    body = resp.json()
    assert body["status"] == "PENDING"
    assert body["needs_review"] is True
    assert body["first_name"] == "Žiga"
    assert body["email"] == "ziga@example.com"


async def test_create_profile_matches_expected_member_without_diacritics(client):
    created = await client.post(
        "/api/expected-members", json={"first_name": "ziga", "last_name": "CUS"}, headers=auth(**ADMIN)
    )
    assert created.status_code == 201
    resp = await client.post("/api/members/me", json={}, headers=auth())
    assert resp.status_code == 201
    assert resp.json()["needs_review"] is False


async def test_create_profile_twice_conflicts(client):
    assert (await client.post("/api/members/me", json={}, headers=auth())).status_code == 201
    resp = await client.post("/api/members/me", json={}, headers=auth())
    assert resp.status_code == 409
    assert resp.json()["error"]["code"] == "profile_exists"


async def test_update_own_profile_only(client):
    await client.post("/api/members/me", json={}, headers=auth())
    resp = await client.patch("/api/members/me", json={"phone": "041 000 000"}, headers=auth())
    assert resp.status_code == 200
    assert resp.json()["phone"] == "041 000 000"
    other = await client.get("/api/members/me", headers=auth(sub="user-2"))
    assert other.status_code == 404


async def test_list_requires_admin(client):
    assert (await client.get("/api/members", headers=auth())).status_code == 403
    await client.post("/api/members/me", json={}, headers=auth())
    resp = await client.get("/api/members", params={"status": "PENDING", "q": "ziga@"}, headers=auth(**ADMIN))
    assert resp.status_code == 200
    assert resp.json()["total"] == 1


async def test_approve_assigns_role_and_activates(client, mock_http):
    member = (await client.post("/api/members/me", json={}, headers=auth())).json()
    assign = mock_keycloak_role_assignment(mock_http, "user-1")
    resp = await client.post(f"/api/members/{member['id']}/approve", headers=auth(**ADMIN))
    assert resp.status_code == 200
    assert resp.json()["status"] == "ACTIVE"
    assert assign.called
    again = await client.post(f"/api/members/{member['id']}/approve", headers=auth(**ADMIN))
    assert again.status_code == 409


async def test_approve_returns_503_when_keycloak_is_down(client, mock_http):
    member = (await client.post("/api/members/me", json={}, headers=auth(sub="user-9"))).json()
    token_route = mock_http.post(f"{ISSUER}/protocol/openid-connect/token").mock(
        side_effect=httpx.ConnectError("down")
    )
    resp = await client.post(f"/api/members/{member['id']}/approve", headers=auth(**ADMIN))
    assert resp.status_code == 503
    assert token_route.call_count == 2  # RETRY_ATTEMPTS
    me = await client.get("/api/members/me", headers=auth(sub="user-9"))
    assert me.json()["status"] == "PENDING"


async def test_reject_and_review(client):
    member = (await client.post("/api/members/me", json={}, headers=auth())).json()
    review = await client.patch(
        f"/api/members/{member['id']}/review",
        json={"needs_review": False, "review_note": "ok"},
        headers=auth(**ADMIN),
    )
    assert review.json()["review_note"] == "ok"
    rejected = await client.post(f"/api/members/{member['id']}/reject", headers=auth(**ADMIN))
    assert rejected.json()["status"] == "REJECTED"


async def test_export_csv(client):
    await client.post("/api/members/me", json={}, headers=auth())
    resp = await client.get("/api/members/export.csv", headers=auth(**ADMIN))
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/csv")
    assert "Čuš" in resp.content.decode("utf-8-sig")


async def test_expected_members_import_and_delete(client):
    csv_data = "ime;priimek;opomba\nAna;Novak;vod Lisice\nŽiga;Čuš;\nana;NOVAK;dvojnik\n"
    resp = await client.post(
        "/api/expected-members/import",
        files={"file": ("clani.csv", csv_data.encode("utf-8"), "text/csv")},
        headers=auth(**ADMIN),
    )
    assert resp.status_code == 200
    assert resp.json() == {"imported": 2, "skipped": 1}
    listing = (await client.get("/api/expected-members", headers=auth(**ADMIN))).json()
    assert listing["total"] == 2
    deleted = await client.delete(f"/api/expected-members/{listing['items'][0]['id']}", headers=auth(**ADMIN))
    assert deleted.status_code == 204


async def test_internal_status(client):
    await client.post("/api/members/me", json={}, headers=auth())
    own = await client.get("/internal/members/user-1/status", headers=auth())
    assert own.status_code == 200
    assert own.json() == {"sub": "user-1", "status": "PENDING", "first_name": "Žiga", "last_name": "Čuš"}
    foreign = await client.get("/internal/members/user-1/status", headers=auth(sub="user-2"))
    assert foreign.status_code == 403
    service = await client.get("/internal/members/user-1/status", headers=auth(sub="svc", roles=("service",)))
    assert service.status_code == 200
    missing = await client.get("/internal/members/nobody/status", headers=auth(sub="nobody"))
    assert missing.status_code == 404
