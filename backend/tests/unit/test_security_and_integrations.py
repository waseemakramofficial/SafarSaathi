"""JWT handling, refresh-token hashing, directions providers, local storage."""
from datetime import datetime, timedelta, timezone

import jwt
import pytest

from app.core.errors import AppError
from app.core.security import TokenManager, hash_refresh_token, new_refresh_token
from app.domain import polyline
from app.domain.files import CheckedImage
from app.integrations.directions import (DirectionsUnavailable, FallbackDirections, GoogleDirections,
                                         NoRouteFound)
from app.integrations.storage import LocalStorage, StorageError

SECRET = "unit-secret-unit-secret-unit-secret-unit-secret-42"


def test_access_token_roundtrip():
    tm = TokenManager(SECRET)
    token, expires_in = tm.create_access_token("abc", ["rider", "driver"])
    assert expires_in == 900  # 15 minutes (FR-AUTH-05)
    claims = tm.decode_access_token(token)
    assert claims["sub"] == "abc" and claims["roles"] == ["rider", "driver"] and claims["type"] == "access"


def test_expired_tampered_and_wrong_type_tokens_are_401():  # AC-AUTH-03
    past = TokenManager(SECRET, now=lambda: datetime.now(timezone.utc) - timedelta(hours=1))
    expired, _ = past.create_access_token("abc", ["rider"])
    tm = TokenManager(SECRET)
    for token, code in [
        (expired, "TOKEN_EXPIRED"),
        ("not-a-jwt", "TOKEN_INVALID"),
        (TokenManager("another-secret-another-secret-12345").create_access_token("abc", [])[0], "TOKEN_INVALID"),
        (jwt.encode({"sub": "abc", "type": "refresh", "exp": 9999999999}, SECRET, algorithm="HS256"), "TOKEN_INVALID"),
        (jwt.encode({"sub": "abc", "type": "access", "exp": 9999999999}, SECRET, algorithm="HS384"), "TOKEN_INVALID"),
        (jwt.encode({"sub": "abc", "type": "access"}, SECRET, algorithm="HS256"), "TOKEN_INVALID"),  # no exp
    ]:
        with pytest.raises(AppError) as e:
            tm.decode_access_token(token)
        assert e.value.status_code == 401 and e.value.code == code


def test_alg_none_rejected():
    unsigned = jwt.encode({"sub": "abc", "type": "access", "exp": 9999999999}, key=None, algorithm="none")
    with pytest.raises(AppError):
        TokenManager(SECRET).decode_access_token(unsigned)


def test_refresh_token_hashing():
    raw = new_refresh_token()
    assert len(raw) >= 60 and raw != new_refresh_token()
    h = hash_refresh_token(raw)
    assert len(h) == 64 and h == hash_refresh_token(raw) and raw not in h


def test_file_tokens():
    tm = TokenManager(SECRET)
    assert tm.decode_file_token(tm.create_file_token("u/cnic/x.jpg", 300)) == "u/cnic/x.jpg"
    access, _ = tm.create_access_token("abc", [])
    with pytest.raises(AppError):
        tm.decode_file_token(access)
    expired = TokenManager(SECRET, now=lambda: datetime.now(timezone.utc) - timedelta(minutes=10))
    with pytest.raises(AppError):
        tm.decode_file_token(expired.create_file_token("p", 300))  # 5-minute URL expired


# ------------------------------------------------------------------ directions
def test_fallback_directions():
    route = FallbackDirections().route((33.6938, 73.0652), (33.6007, 73.0679))
    straight = 10_355  # ~10.35 km
    assert abs(route.distance_meters - straight * 1.3) < 200
    assert route.duration_seconds == pytest.approx(route.distance_meters / (30000 / 3600), abs=1)
    assert len(polyline.decode(route.polyline)) == 2


class _Resp:
    def __init__(self, status, payload):
        self.status_code, self._payload = status, payload

    def json(self):
        return self._payload


class _Client:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    def get(self, url, params=None, timeout=None):
        self.calls.append((url, params, timeout))
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


OK = {"status": "OK", "routes": [{"overview_polyline": {"points": "abc"},
                                  "legs": [{"distance": {"value": 8200}, "duration": {"value": 1260}}]}]}

def test_google_directions_parses_and_sends_server_key():
    client = _Client([_Resp(200, OK)])
    route = GoogleDirections("server-key", client=client).route((33.69, 73.06), (33.60, 73.06))
    assert (route.polyline, route.distance_meters, route.duration_seconds) == ("abc", 8200, 1260)
    url, params, timeout = client.calls[0]
    assert params["key"] == "server-key" and params["mode"] == "driving" and timeout == 5.0


def test_google_directions_retries_once_then_503():  # NFR-REL-02
    client = _Client([TimeoutError("t"), _Resp(200, OK)])
    assert GoogleDirections("k", client=client).route((1, 1), (2, 2)).distance_meters == 8200
    client = _Client([TimeoutError("t"), TimeoutError("t")])
    with pytest.raises(DirectionsUnavailable):
        GoogleDirections("k", client=client).route((1, 1), (2, 2))
    assert len(client.calls) == 2


def test_google_directions_error_statuses():
    with pytest.raises(NoRouteFound):
        GoogleDirections("k", client=_Client([_Resp(200, {"status": "ZERO_RESULTS", "routes": []})])).route((1, 1), (2, 2))
    with pytest.raises(DirectionsUnavailable):
        GoogleDirections("k", client=_Client([_Resp(200, {"status": "REQUEST_DENIED"})])).route((1, 1), (2, 2))
    with pytest.raises(DirectionsUnavailable):
        GoogleDirections("k", client=_Client([_Resp(503, {}), _Resp(502, {})])).route((1, 1), (2, 2))


# ------------------------------------------------------------------ local storage
def test_local_storage_paths_and_signed_urls(tmp_path):
    tm = TokenManager(SECRET)
    store = LocalStorage(str(tmp_path), "http://localhost:8000", tm)
    path = store.save_image("user-1", "cnic", CheckedImage(b"\xff\xd8\xffdata", "jpg", "image/jpeg"))
    assert path.startswith("user-1/cnic/") and path.endswith(".jpg") and len(path.split("/")[-1]) == 36
    url = store.signed_url(path)
    assert url.startswith("http://localhost:8000/api/v1/files/")
    token = url.rsplit("/", 1)[1]
    assert store.open(tm.decode_file_token(token)).read_bytes() == b"\xff\xd8\xffdata"
    with pytest.raises(StorageError):
        store.open("../../etc/passwd")
    assert store.signed_url(None) is None
