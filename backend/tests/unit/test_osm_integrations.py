"""OSRM routing and Photon place search, with fake HTTP clients (no network)."""
import pytest

from app.core.errors import AppError
from app.domain.geo import ServiceArea
from app.integrations.directions import DirectionsUnavailable, NoRouteFound, OsrmDirections
from app.integrations.places import NoPlaces, PhotonPlaces, PlacesUnavailable, parse_photon
from app.services.places_service import PlacesService
from tests.support.memory import MemoryUnitOfWork


class _Resp:
    def __init__(self, status, payload):
        self.status_code, self._payload = status, payload

    def json(self):
        if isinstance(self._payload, Exception):
            raise self._payload
        return self._payload


class _Client:
    def __init__(self, *responses):
        self.responses, self.calls = list(responses), []

    def get(self, url, params=None, timeout=None, headers=None):
        self.calls.append({"url": url, "params": params, "timeout": timeout, "headers": headers})
        item = self.responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return item


AREA = ServiceArea.from_json(None)
F7, SADDAR = (33.7215, 73.0433), (33.5973, 73.0479)


# ------------------------------------------------------------------ OSRM
def test_osrm_route_parses_and_uses_lng_lat_order():
    client = _Client(_Resp(200, {"code": "Ok", "routes": [{"geometry": "abc", "distance": 15234.6, "duration": 1500.4}]}))
    route = OsrmDirections("https://osrm.test", client=client).route(F7, SADDAR)
    assert (route.polyline, route.distance_meters, route.duration_seconds) == ("abc", 15235, 1500)
    call = client.calls[0]
    assert call["url"] == "https://osrm.test/route/v1/driving/73.043300,33.721500;73.047900,33.597300"
    assert call["params"]["overview"] == "full" and call["params"]["geometries"] == "polyline"
    assert "SafarSaathi" in call["headers"]["User-Agent"]


def test_osrm_no_route_is_422_case_even_with_http_400():
    client = _Client(_Resp(400, {"code": "NoRoute", "message": "Impossible route"}))
    with pytest.raises(NoRouteFound):
        OsrmDirections(client=client).route(F7, SADDAR)


def test_osrm_failures_become_unavailable_after_one_retry():
    client = _Client(TimeoutError("t"), TimeoutError("t"))
    with pytest.raises(DirectionsUnavailable):
        OsrmDirections(client=client).route(F7, SADDAR)
    assert len(client.calls) == 2
    with pytest.raises(DirectionsUnavailable):
        OsrmDirections(client=_Client(_Resp(503, {}), _Resp(503, {}))).route(F7, SADDAR)
    with pytest.raises(DirectionsUnavailable):
        OsrmDirections(client=_Client(_Resp(200, {"code": "Ok", "routes": [{"distance": 1}]}))).route(F7, SADDAR)
    assert OsrmDirections(client=_Client(TimeoutError("t"), _Resp(200, {"code": "Ok", "routes": [
        {"geometry": "x", "distance": 10, "duration": 5}]}))).route(F7, SADDAR).distance_meters == 10


# ------------------------------------------------------------------ Photon
def feature(lat, lng, **props):
    return {"type": "Feature", "geometry": {"type": "Point", "coordinates": [lng, lat]}, "properties": props}


CENTAURUS = feature(33.7077, 73.0503, name="The Centaurus", street="Jinnah Avenue", district="F-8", city="Islamabad")
LAHORE_MALL = feature(31.4697, 74.2728, name="Emporium Mall", city="Lahore")


def test_photon_parsing_labels():
    places = parse_photon({"features": [
        CENTAURUS,
        feature(33.6, 73.05, street="Murree Road", housenumber="12", city="Rawalpindi"),
        CENTAURUS,  # duplicate dropped
        {"geometry": {}},  # malformed dropped
    ]})
    assert [(p.name, p.address) for p in places] == [
        ("The Centaurus", "Jinnah Avenue, F-8, Islamabad"),
        ("12 Murree Road", "Rawalpindi"),
    ]
    assert places[0].latitude == 33.7077 and places[0].longitude == 73.0503


def test_photon_search_biases_and_filters_to_service_area():
    client = _Client(_Resp(200, {"features": [LAHORE_MALL, CENTAURUS]}))
    out = PhotonPlaces("https://photon.test", client=client).search("mall", (33.70, 73.05), AREA, 5)
    assert [p.name for p in out] == ["The Centaurus"]
    params = client.calls[0]["params"]
    assert client.calls[0]["url"] == "https://photon.test/api/"
    assert params["q"] == "mall" and params["lat"] == 33.70 and params["lon"] == 73.05
    assert params["bbox"] == "72.8,33.45,73.3,33.8"


def test_photon_reverse_and_failure():
    p = PhotonPlaces(client=_Client(_Resp(200, {"features": [CENTAURUS]}))).reverse(33.7077, 73.0503)
    assert p.name == "The Centaurus"
    assert PhotonPlaces(client=_Client(_Resp(200, {"features": []}))).reverse(33.7, 73.0) is None
    with pytest.raises(PlacesUnavailable):
        PhotonPlaces(client=_Client(TimeoutError("t"), TimeoutError("t"))).search("x", None, AREA, 5)


# ------------------------------------------------------------------ service
def test_places_service_validation_and_errors():
    svc = PlacesService(MemoryUnitOfWork(), PhotonPlaces(client=_Client(_Resp(200, {"features": [CENTAURUS]}))))
    assert svc.search(None, "  centaurus  ", 33.7, 73.05)[0]["name"] == "The Centaurus"
    for kwargs in ({"query": "a"}, {"query": "x" * 101}, {"query": "mall", "limit": 0},
                   {"query": "mall", "lat": 95.0, "lng": 73.0}):
        with pytest.raises(AppError) as e:
            svc.search(None, **kwargs)
        assert e.value.status_code == 422
    down = PlacesService(MemoryUnitOfWork(), NoPlaces())
    with pytest.raises(AppError) as e:
        down.search(None, "mall")
    assert (e.value.status_code, e.value.code) == (503, "MAPS_UNAVAILABLE")
    assert down.reverse(None, 33.7, 73.0) is None          # reverse failure is silent
    with pytest.raises(AppError):
        down.reverse(None, None, 73.0)
