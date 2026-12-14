"""HTTP-level tests through FastAPI (routing, envelopes, status codes, auth matrix, multipart).

Needs fastapi + httpx (pip install -r requirements-dev.txt). Uses the in-memory unit of
work, so no database is required. Skipped automatically when FastAPI is not installed.
"""
from datetime import timedelta

import pytest

fastapi = pytest.importorskip("fastapi")
pytest.importorskip("httpx")
from fastapi.testclient import TestClient  # noqa: E402

from app.core import deps  # noqa: E402
from app.core.clock import today_pkt  # noqa: E402
from app.core.security import TokenManager  # noqa: E402
from app.domain.entities import User  # noqa: E402
from app.domain.enums import Role  # noqa: E402
from app.main import create_app  # noqa: E402
from app.routers.system import get_db_check  # noqa: E402
from app.integrations.places import Place  # noqa: E402
from tests.support.fakes import JPEG, PNG, FakeDirections, FakeStorage, FastHasher  # noqa: E402
from tests.support.memory import MemoryUnitOfWork  # noqa: E402

SECRET = "api-test-secret-api-test-secret-123456"
API = "/api/v1"
FUTURE = (today_pkt() + timedelta(days=365)).isoformat()
F7 = {"latitude": 33.7215, "longitude": 73.0433}
SADDAR = {"latitude": 33.5973, "longitude": 73.0479}


class _FakePlaces:
    def search(self, query, near, area, limit):
        return [Place("The Centaurus", "Jinnah Avenue, F-8, Islamabad", 33.7077, 73.0503)][:limit]

    def reverse(self, latitude, longitude):
        return Place("Faisal Avenue", "Islamabad", latitude, longitude)


class Ctx:
    def __init__(self):
        self.uow = MemoryUnitOfWork()
        self.hasher = FastHasher()
        self.storage = FakeStorage()
        self.directions = FakeDirections()
        self.tokens = TokenManager(SECRET)
        app = create_app()
        app.dependency_overrides[deps.get_uow] = lambda: self.uow
        app.dependency_overrides[deps.get_hasher] = lambda: self.hasher
        app.dependency_overrides[deps.get_storage] = lambda: self.storage
        app.dependency_overrides[deps.get_directions] = lambda: self.directions
        app.dependency_overrides[deps.get_token_manager] = lambda: self.tokens
        app.dependency_overrides[get_db_check] = lambda: True
        app.dependency_overrides[deps.get_places] = lambda: _FakePlaces()
        self.client = TestClient(app, raise_server_exceptions=False)

    def register_and_login(self, name="Ayesha Khan", mobile="03001234567", password="Passw0rdX") -> dict:
        r = self.client.post(f"{API}/auth/register", json={"full_name": name, "mobile_number": mobile, "password": password})
        assert r.status_code == 201, r.text
        r = self.client.post(f"{API}/auth/login", json={"mobile_number": mobile, "password": password})
        assert r.status_code == 200, r.text
        return r.json()["data"]

    def admin_tokens(self) -> dict:
        user = User(full_name="Admin One", mobile_number="+923339999999", password_hash=self.hasher.hash("Adm1nPass"))
        self.uow.users.add(user)
        self.uow.users.add_role(user.id, Role.ADMIN)
        self.uow.commit()
        return self.client.post(f"{API}/auth/login", json={"mobile_number": "03339999999", "password": "Adm1nPass"}).json()["data"]


def H(tokens: dict) -> dict:
    return {"Authorization": f"Bearer {tokens['access_token']}"}


@pytest.fixture
def ctx():
    return Ctx()


# ------------------------------------------------------------------ envelopes and system
def test_health_and_openapi(ctx):
    r = ctx.client.get(f"{API}/health")
    assert r.status_code == 200 and r.json()["data"]["status"] == "ok"
    assert r.headers["X-Content-Type-Options"] == "nosniff" and r.headers["X-Request-ID"]
    paths = ctx.client.get(f"{API}/openapi.json").json()["paths"]
    assert len([p for p in paths if p.startswith(API)]) >= 17


def test_unknown_route_and_bad_json_use_error_envelope(ctx):
    r = ctx.client.get(f"{API}/nope")
    assert r.status_code == 404 and r.json()["error"]["code"] == "NOT_FOUND"
    r = ctx.client.post(f"{API}/auth/login", content=b"{not json", headers={"Content-Type": "application/json"})
    assert r.status_code == 400 and r.json()["error"]["code"] == "BAD_REQUEST"
    r = ctx.client.post(f"{API}/auth/login", json={"mobile_number": "03001234567"})
    assert r.status_code == 422 and r.json()["error"]["details"][0]["field"] == "password"


# ------------------------------------------------------------------ auth (AC-AUTH-01..05)
def test_register_login_refresh_logout(ctx):
    r = ctx.client.post(f"{API}/auth/register", json={"full_name": "Ayesha Khan", "mobile_number": "03001234567",
                                                     "password": "Passw0rdX", "email": "ayesha@example.com"})
    assert r.status_code == 201
    assert r.json()["data"]["roles"] == ["rider"] and r.json()["data"]["mobile_number"] == "+923001234567"
    assert ctx.client.post(f"{API}/auth/register", json={"full_name": "X Y", "mobile_number": "+923001234567",
                                                         "password": "Passw0rdX"}).status_code == 409
    r = ctx.client.post(f"{API}/auth/register", json={"full_name": "X Y", "mobile_number": "03001234500", "password": "abc123"})
    assert r.status_code == 422 and r.json()["error"]["details"][0]["field"] == "password"

    tokens = ctx.client.post(f"{API}/auth/login", json={"mobile_number": "03001234567", "password": "Passw0rdX"}).json()["data"]
    assert tokens["expires_in"] == 900 and tokens["user"]["roles"] == ["rider"]
    r = ctx.client.post(f"{API}/auth/refresh", json={"refresh_token": tokens["refresh_token"]})
    assert r.status_code == 200
    new = r.json()["data"]
    assert ctx.client.post(f"{API}/auth/refresh", json={"refresh_token": tokens["refresh_token"]}).status_code == 401
    assert ctx.client.post(f"{API}/auth/refresh", json={"refresh_token": new["refresh_token"]}).status_code == 401  # all revoked

    fresh = ctx.client.post(f"{API}/auth/login", json={"mobile_number": "03001234567", "password": "Passw0rdX"}).json()["data"]
    assert ctx.client.post(f"{API}/auth/logout", json={"refresh_token": fresh["refresh_token"]}, headers=H(fresh)).status_code == 204
    assert ctx.client.post(f"{API}/auth/refresh", json={"refresh_token": fresh["refresh_token"]}).status_code == 401


def test_login_failure_is_401_generic(ctx):
    ctx.register_and_login()
    r = ctx.client.post(f"{API}/auth/login", json={"mobile_number": "03001234567", "password": "wrong1234"})
    assert r.status_code == 401 and r.json()["error"]["code"] == "AUTH_INVALID_CREDENTIALS"


def test_protected_endpoints_reject_missing_bad_expired_tokens(ctx):  # AC-AUTH-03
    expired = TokenManager(SECRET, access_ttl_minutes=-1).create_access_token("00000000-0000-0000-0000-000000000000", [])[0]
    for headers, code in [({}, "TOKEN_INVALID"), ({"Authorization": "Bearer abc"}, "TOKEN_INVALID"),
                          ({"Authorization": f"Bearer {expired}"}, "TOKEN_EXPIRED")]:
        for method, path in [("get", "/users/me"), ("get", "/verification/status"), ("post", "/rides/estimate"),
                             ("get", "/admin/dashboard/summary"), ("post", "/users/me/roles/driver")]:
            r = getattr(ctx.client, method)(f"{API}{path}", headers=headers, **({"json": {}} if method == "post" else {}))
            assert r.status_code == 401 and r.json()["error"]["code"] == code, (path, r.text)


def test_rider_token_on_admin_endpoints_is_403(ctx):  # AC-AUTH-03
    t = ctx.register_and_login()
    for method, path in [("get", "/admin/dashboard/summary"), ("get", "/admin/verifications"),
                         ("get", "/admin/verifications/x"), ("post", "/admin/verifications/x/approve")]:
        r = getattr(ctx.client, method)(f"{API}{path}", headers=H(t))
        assert r.status_code == 403 and r.json()["error"]["code"] == "FORBIDDEN"


# ------------------------------------------------------------------ profile (AC-PRF-01, AC-ROL-01)
def test_profile_patch_and_driver_role(ctx):
    t = ctx.register_and_login()
    r = ctx.client.patch(f"{API}/users/me", json={"full_name": "Ayesha Bibi", "email": "a@b.com"}, headers=H(t))
    assert r.status_code == 200 and r.json()["data"]["full_name"] == "Ayesha Bibi"
    r = ctx.client.patch(f"{API}/users/me", json={"roles": ["admin"], "status": "ACTIVE"}, headers=H(t))
    assert r.status_code == 422  # cannot change roles/status
    r = ctx.client.post(f"{API}/users/me/roles/driver", headers=H(t))
    assert r.status_code == 201 and r.json()["data"] == {"roles": ["rider", "driver"], "driver_status": "NOT_SUBMITTED"}
    assert ctx.client.post(f"{API}/users/me/roles/driver", headers=H(t)).status_code == 409
    me = ctx.client.get(f"{API}/users/me", headers=H(t)).json()["data"]
    assert me["driver"]["status"] == "NOT_SUBMITTED" and me["cnic_status"] == "NOT_SUBMITTED"


# ------------------------------------------------------------------ verification + admin (WF-02)
def test_full_verification_flow_over_http(ctx):
    admin = ctx.admin_tokens()
    t = ctx.register_and_login()
    ctx.client.post(f"{API}/users/me/roles/driver", headers=H(t))

    # invalid CNIC → 422, nothing stored (AC-VER-01)
    r = ctx.client.post(f"{API}/verification/cnic", headers=H(t), data={"cnic_number": "374051234567"},
                        files={"front_image": ("f.jpg", JPEG, "image/jpeg"), "back_image": ("b.jpg", JPEG, "image/jpeg")})
    assert r.status_code == 422
    # non-image disguised as .jpg → 415
    r = ctx.client.post(f"{API}/verification/cnic", headers=H(t), data={"cnic_number": "37405-1234567-1"},
                        files={"front_image": ("f.jpg", b"%PDF-1.4 ...", "image/jpeg"), "back_image": ("b.jpg", JPEG, "image/jpeg")})
    assert r.status_code == 415
    # > 5 MB → 413
    big = JPEG + b"\x00" * (5 * 1024 * 1024)
    r = ctx.client.post(f"{API}/verification/cnic", headers=H(t), data={"cnic_number": "37405-1234567-1"},
                        files={"front_image": ("f.jpg", big, "image/jpeg"), "back_image": ("b.jpg", JPEG, "image/jpeg")})
    assert r.status_code == 413
    assert ctx.uow.documents.rows == {}

    cnic = ctx.client.post(f"{API}/verification/cnic", headers=H(t), data={"cnic_number": "37405-1234567-1"},
                           files={"front_image": ("f.jpg", JPEG, "image/jpeg"), "back_image": ("b.png", PNG, "image/png")})
    assert cnic.status_code == 201 and cnic.json()["data"]["status"] == "PENDING"
    lic = ctx.client.post(f"{API}/verification/driving-licence", headers=H(t),
                          data={"licence_number": "LHR-1", "expiry_date": FUTURE},
                          files={"front_image": ("l.jpg", JPEG, "image/jpeg")})
    assert lic.status_code == 201
    yesterday = (today_pkt() - timedelta(days=1)).isoformat()
    assert ctx.client.post(f"{API}/verification/driving-licence", headers=H(t),
                           data={"licence_number": "LHR-1", "expiry_date": yesterday},
                           files={"front_image": ("l.jpg", JPEG, "image/jpeg")}).status_code == 422  # AC-VER-02
    veh = ctx.client.post(f"{API}/driver/vehicle", headers=H(t), json={
        "registration_number": "abc-123", "make": "Suzuki", "model": "Cultus", "color": "White", "manufacture_year": 2019})
    assert veh.status_code == 201 and veh.json()["data"]["registration_number"] == "ABC-123"
    reg = ctx.client.post(f"{API}/verification/vehicle-registration", headers=H(t),
                          data={"vehicle_id": veh.json()["data"]["id"]}, files={"front_image": ("r.jpg", JPEG, "image/jpeg")})
    assert reg.status_code == 201

    st = ctx.client.get(f"{API}/verification/status", headers=H(t)).json()["data"]
    assert st["driver_status"] == "PENDING" and len(st["documents"]) == 3

    # admin queue, detail, reject, approve (AC-ADM-02, AC-VER-04, AC-VER-05)
    q = ctx.client.get(f"{API}/admin/verifications", headers=H(admin))
    assert q.status_code == 200 and q.json()["meta"]["total"] == 3
    assert [i["document_type"] for i in q.json()["data"]] == ["CNIC", "DRIVING_LICENCE", "VEHICLE_REGISTRATION"]
    d = ctx.client.get(f"{API}/admin/verifications/{cnic.json()['data']['id']}", headers=H(admin)).json()["data"]
    assert d["document_number"] == "3740512345671" and d["file_urls"]["front"]

    r = ctx.client.post(f"{API}/admin/verifications/{lic.json()['data']['id']}/reject", headers=H(admin), json={"reason": "short"})
    assert r.status_code == 422
    r = ctx.client.post(f"{API}/admin/verifications/{lic.json()['data']['id']}/reject", headers=H(admin),
                        json={"reason": "Licence photo is blurred"})
    assert r.status_code == 200 and r.json()["data"]["driver_status"] == "REJECTED"
    lic2 = ctx.client.post(f"{API}/verification/driving-licence", headers=H(t),
                           data={"licence_number": "LHR-1", "expiry_date": FUTURE},
                           files={"front_image": ("l.jpg", JPEG, "image/jpeg")})
    assert lic2.status_code == 201

    for doc_id in (cnic.json()["data"]["id"], lic2.json()["data"]["id"], reg.json()["data"]["id"]):
        r = ctx.client.post(f"{API}/admin/verifications/{doc_id}/approve", headers=H(admin))
        assert r.status_code == 200
    assert r.json()["data"]["driver_status"] == "VERIFIED"
    assert ctx.client.post(f"{API}/admin/verifications/{doc_id}/approve", headers=H(admin)).status_code == 409

    s = ctx.client.get(f"{API}/admin/dashboard/summary", headers=H(admin)).json()["data"]
    assert s["verified_drivers"] == 1 and s["pending_documents"] == 0 and s["total_users"] == 2

    # fare estimate now allowed (CNIC approved)
    e = ctx.client.post(f"{API}/rides/estimate", headers=H(t), json={"pickup": F7, "destination": SADDAR})
    assert e.status_code == 200 and e.json()["data"]["fare"]["total"] == 533.0


# ------------------------------------------------------------------ estimate errors (AC-BKG-01, 04)
def test_estimate_error_codes(ctx):
    t = ctx.register_and_login()
    r = ctx.client.post(f"{API}/rides/estimate", headers=H(t), json={"pickup": F7, "destination": SADDAR})
    assert r.status_code == 403 and r.json()["error"]["code"] == "CNIC_NOT_APPROVED"

    ctx.uow.users.get_by_mobile("+923001234567")  # approve CNIC directly
    admin = ctx.admin_tokens()
    c = ctx.client.post(f"{API}/verification/cnic", headers=H(t), data={"cnic_number": "3740512345671"},
                        files={"front_image": ("f.jpg", JPEG, "image/jpeg"), "back_image": ("b.jpg", JPEG, "image/jpeg")})
    ctx.client.post(f"{API}/admin/verifications/{c.json()['data']['id']}/approve", headers=H(admin))

    r = ctx.client.post(f"{API}/rides/estimate", headers=H(t), json={"pickup": F7, "destination": {"latitude": 31.52, "longitude": 74.35}})
    assert r.status_code == 422 and r.json()["error"]["code"] == "OUTSIDE_SERVICE_AREA"
    r = ctx.client.post(f"{API}/rides/estimate", headers=H(t), json={"pickup": F7, "destination": F7})
    assert r.status_code == 422 and r.json()["error"]["code"] == "TRIP_TOO_SHORT"
    r = ctx.client.post(f"{API}/rides/estimate", headers=H(t), json={"pickup": F7})
    assert r.status_code == 422 and r.json()["error"]["code"] == "VALIDATION_ERROR"
    ctx.directions.mode = "down"
    r = ctx.client.post(f"{API}/rides/estimate", headers=H(t), json={"pickup": F7, "destination": SADDAR})
    assert r.status_code == 503 and r.json()["error"]["code"] == "MAPS_UNAVAILABLE"


def test_cors_only_admin_origin(ctx):  # NFR-SEC-09
    ok = ctx.client.options(f"{API}/auth/login", headers={"Origin": "http://localhost:5000",
                                                          "Access-Control-Request-Method": "POST"})
    assert ok.headers.get("access-control-allow-origin") == "http://localhost:5000"
    bad = ctx.client.options(f"{API}/auth/login", headers={"Origin": "https://evil.example",
                                                           "Access-Control-Request-Method": "POST"})
    assert "access-control-allow-origin" not in bad.headers


def test_places_search_and_reverse(ctx):
    t = ctx.register_and_login()
    r = ctx.client.get(f"{API}/places/search", params={"q": "centaurus", "lat": 33.7, "lng": 73.05}, headers=H(t))
    assert r.status_code == 200 and r.json()["data"][0]["name"] == "The Centaurus"
    assert ctx.client.get(f"{API}/places/search", params={"q": "a"}, headers=H(t)).status_code == 422
    assert ctx.client.get(f"{API}/places/search", params={"q": "mall"}).status_code == 401
    r = ctx.client.get(f"{API}/places/reverse", params={"lat": 33.7, "lng": 73.05}, headers=H(t))
    assert r.status_code == 200 and r.json()["data"]["name"] == "Faisal Avenue"


# ------------------------------------------------------------------ increment 1b over HTTP
def _verified_driver_and_rider(ctx):
    admin = ctx.admin_tokens()
    d = ctx.register_and_login("Bilal Ahmed", "03007654321")
    ctx.client.post(f"{API}/users/me/roles/driver", headers=H(d))
    docs = [ctx.client.post(f"{API}/verification/cnic", headers=H(d), data={"cnic_number": "37405-7654321-1"},
                            files={"front_image": ("f.jpg", JPEG, "image/jpeg"),
                                   "back_image": ("b.jpg", JPEG, "image/jpeg")}).json()["data"]["id"],
            ctx.client.post(f"{API}/verification/driving-licence", headers=H(d),
                            data={"licence_number": "LHR-1", "expiry_date": FUTURE},
                            files={"front_image": ("l.jpg", JPEG, "image/jpeg")}).json()["data"]["id"]]
    veh = ctx.client.post(f"{API}/driver/vehicle", headers=H(d), json={
        "registration_number": "LEA-777", "make": "Toyota", "model": "Corolla", "color": "Black",
        "manufacture_year": 2018}).json()["data"]
    docs.append(ctx.client.post(f"{API}/verification/vehicle-registration", headers=H(d), data={"vehicle_id": veh["id"]},
                                files={"front_image": ("r.jpg", JPEG, "image/jpeg")}).json()["data"]["id"])
    r = ctx.register_and_login("Ayesha Khan", "03001234567")
    docs.append(ctx.client.post(f"{API}/verification/cnic", headers=H(r), data={"cnic_number": "37405-1234567-1"},
                                files={"front_image": ("f.jpg", JPEG, "image/jpeg"),
                                       "back_image": ("b.jpg", JPEG, "image/jpeg")}).json()["data"]["id"])
    for doc in docs:
        assert ctx.client.post(f"{API}/admin/verifications/{doc}/approve", headers=H(admin)).status_code == 200
    return admin, d, r


def test_ride_lifecycle_over_http(ctx):
    admin, d, r = _verified_driver_and_rider(ctx)
    assert ctx.client.put(f"{API}/driver/availability", headers=H(r), json={"is_available": True}).status_code == 403
    assert ctx.client.put(f"{API}/driver/availability", headers=H(d), json={"is_available": True}).status_code == 200
    assert ctx.client.put(f"{API}/driver/location", headers=H(d),
                          json={"latitude": 33.6950, "longitude": 73.0660}).status_code == 204
    assert ctx.client.get(f"{API}/rides/active", headers=H(r)).json()["data"] is None

    b = ctx.client.post(f"{API}/rides", headers=H(r), json={"pickup": F7, "destination": SADDAR})
    assert b.status_code == 201 and b.json()["data"]["status"] == "REQUESTED"
    rid = b.json()["data"]["id"]
    assert ctx.client.post(f"{API}/rides", headers=H(r), json={"pickup": F7, "destination": SADDAR}).status_code == 409

    offer = ctx.client.get(f"{API}/driver/offers/current", headers=H(d)).json()["data"]
    assert offer["ride_id"] == rid and offer["fare_total"] == 533.0
    a = ctx.client.post(f"{API}/driver/offers/{offer['offer_id']}/accept", headers=H(d))
    assert a.status_code == 200 and a.json()["data"]["status"] == "ACCEPTED"
    assert ctx.client.get(f"{API}/rides/active", headers=H(r)).json()["data"]["driver"]["vehicle"]["make"] == "Toyota"

    assert ctx.client.post(f"{API}/rides/{rid}/start", headers=H(d)).status_code == 409   # must arrive first
    assert ctx.client.post(f"{API}/rides/{rid}/arrived", headers=H(r)).status_code == 403
    for step in ("arrived", "start", "complete"):
        assert ctx.client.post(f"{API}/rides/{rid}/{step}", headers=H(d)).status_code == 200
    assert ctx.client.post(f"{API}/rides/{rid}/cancel", headers=H(r), json={}).status_code == 409

    assert ctx.client.post(f"{API}/rides/{rid}/rating", headers=H(r), json={"stars": 5}).status_code == 201
    assert ctx.client.post(f"{API}/rides/{rid}/rating", headers=H(r), json={"stars": 5}).status_code == 409
    h = ctx.client.get(f"{API}/rides/history", headers=H(r)).json()
    assert h["meta"]["total"] == 1 and h["data"][0]["counterpart_name"] == "Bilal Ahmed"
    detail = ctx.client.get(f"{API}/rides/{rid}", headers=H(r)).json()["data"]
    assert [x["to"] for x in detail["status_history"]][-1] == "COMPLETED"

    # admin views (FR-ADM-10, 11) and analytics
    assert ctx.client.get(f"{API}/admin/rides?status=COMPLETED", headers=H(admin)).json()["meta"]["total"] == 1
    assert ctx.client.get(f"{API}/admin/rides/{rid}", headers=H(admin)).json()["data"]["offers"][0]["status"] == "ACCEPTED"
    an = ctx.client.get(f"{API}/admin/analytics", headers=H(admin)).json()["data"]
    assert an["completion_rate"] == 100.0
    assert ctx.client.get(f"{API}/admin/analytics", headers=H(r)).status_code == 403


def test_reject_offer_cancel_and_admin_controls_over_http(ctx):
    admin, d, r = _verified_driver_and_rider(ctx)
    ctx.client.put(f"{API}/driver/availability", headers=H(d), json={"is_available": True})
    ctx.client.put(f"{API}/driver/location", headers=H(d), json={"latitude": 33.6950, "longitude": 73.0660})
    rid = ctx.client.post(f"{API}/rides", headers=H(r), json={"pickup": F7, "destination": SADDAR}).json()["data"]["id"]
    offer = ctx.client.get(f"{API}/driver/offers/current", headers=H(d)).json()["data"]
    assert ctx.client.post(f"{API}/driver/offers/{offer['offer_id']}/reject", headers=H(d)).status_code == 204
    assert ctx.client.get(f"{API}/rides/{rid}", headers=H(r)).json()["data"]["status"] == "NO_DRIVER_FOUND"

    rid = ctx.client.post(f"{API}/rides", headers=H(r), json={"pickup": F7, "destination": SADDAR}).json()["data"]["id"]
    # a new ride is a new offer for the same driver; the rider cancels while it is pending
    c = ctx.client.post(f"{API}/rides/{rid}/cancel", headers=H(r), json={"reason": "Plans changed"})
    assert c.status_code == 200 and c.json()["data"]["cancellation"]["cancelled_by_role"] == "rider"
    assert ctx.client.get(f"{API}/driver/offers/current", headers=H(d)).json()["data"] is None

    # fares, settings, users, audit
    f = ctx.client.put(f"{API}/admin/fare-config", headers=H(admin),
                       json={"base_fare": 120, "per_km_rate": 45, "per_minute_rate": 5})
    assert f.status_code == 200 and f.json()["data"]["base_fare"] == 120.0
    s = ctx.client.put(f"{API}/admin/settings", headers=H(admin), json={"settings": {"offer_timeout_seconds": 40}})
    assert s.status_code == 200
    assert ctx.client.put(f"{API}/admin/settings", headers=H(admin),
                          json={"settings": {"offer_timeout_seconds": 1}}).status_code == 422
    users = ctx.client.get(f"{API}/admin/users?q=ayesha", headers=H(admin)).json()
    assert users["meta"]["total"] == 1
    uid = users["data"][0]["id"]
    assert ctx.client.patch(f"{API}/admin/users/{uid}/status", headers=H(admin),
                            json={"status": "SUSPENDED", "reason": "Repeated no-shows"}).status_code == 200
    assert ctx.client.get(f"{API}/users/me", headers=H(r)).status_code == 403
    actions = [a["action"] for a in ctx.client.get(f"{API}/admin/audit-logs", headers=H(admin)).json()["data"]]
    assert {"FARE_CONFIG_CHANGED", "SETTINGS_CHANGED", "USER_SUSPENDED"} <= set(actions)


def test_account_endpoints_over_http(ctx):
    t = ctx.register_and_login()
    assert ctx.client.post(f"{API}/auth/change-password", headers=H(t),
                           json={"current_password": "wrong", "new_password": "NewPassw0rd"}).status_code == 401
    assert ctx.client.post(f"{API}/auth/change-password", headers=H(t),
                           json={"current_password": "Passw0rdX", "new_password": "NewPassw0rd"}).status_code == 204
    t = ctx.client.post(f"{API}/auth/login", json={"mobile_number": "03001234567",
                                                   "password": "NewPassw0rd"}).json()["data"]
    p = ctx.client.put(f"{API}/users/me/photo", headers=H(t), files={"photo": ("me.jpg", JPEG, "image/jpeg")})
    assert p.status_code == 200 and p.json()["data"]["photo_url"]
    assert ctx.client.get(f"{API}/users/me", headers=H(t)).json()["data"]["photo_url"]
    c = ctx.client.post(f"{API}/users/me/emergency-contacts", headers=H(t),
                        json={"name": "Sara Khan", "mobile_number": "03111234567"})
    assert c.status_code == 201
    assert len(ctx.client.get(f"{API}/users/me/emergency-contacts", headers=H(t)).json()["data"]) == 1
    assert ctx.client.delete(f"{API}/users/me/emergency-contacts/{c.json()['data']['id']}",
                             headers=H(t)).status_code == 204
    sp = ctx.client.post(f"{API}/fares/split-preview", headers=H(t), json={
        "distance_meters": 10000, "duration_seconds": 1200,
        "passengers": [{"label": "Ali", "pickup_at_m": 0, "dropoff_at_m": 10000},
                       {"label": "Sara", "pickup_at_m": 2000, "dropoff_at_m": 8000}]})
    assert sp.status_code == 200 and len(sp.json()["data"]["passengers"]) == 2
