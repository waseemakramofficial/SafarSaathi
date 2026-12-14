"""Route providers (FR-BKG-05, FR-BKG-13, NFR-REL-02).

* GoogleDirections – Directions API with the server-side key, 5 s timeout, one retry.
* OsrmDirections – OpenStreetMap road routing (OSRM), no key. The public demo server
  is for light development use only; self-host or switch to Google for the pilot.
* FallbackDirections – no network: straight line × 1.3 road factor at 30 km/h average.
  For development and demos without a billing-enabled Google key. Not for the pilot.
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Protocol

from app.domain import polyline
from app.domain.geo import haversine_m


@dataclass(frozen=True)
class Route:
    polyline: str
    distance_meters: int
    duration_seconds: int


class DirectionsUnavailable(Exception):
    """Provider failed or timed out → 503 MAPS_UNAVAILABLE."""


class NoRouteFound(Exception):
    """Provider answered but there is no driving route → 422."""


class DirectionsProvider(Protocol):
    def route(self, origin: tuple[float, float], destination: tuple[float, float]) -> Route: ...


class FallbackDirections:
    ROAD_FACTOR = 1.3
    AVERAGE_SPEED_MPS = 30_000 / 3600  # 30 km/h city average

    def route(self, origin: tuple[float, float], destination: tuple[float, float]) -> Route:
        straight = haversine_m(origin[0], origin[1], destination[0], destination[1])
        distance = max(1, int(round(straight * self.ROAD_FACTOR)))
        duration = max(1, int(math.ceil(distance / self.AVERAGE_SPEED_MPS)))
        return Route(polyline.encode([origin, destination]), distance, duration)


class GoogleDirections:
    ENDPOINT = "https://maps.googleapis.com/maps/api/directions/json"

    def __init__(self, api_key: str, timeout: float = 5.0, retries: int = 1, client=None):
        self.api_key = api_key
        self.timeout = timeout
        self.retries = retries
        self._client = client  # injectable httpx.Client for tests

    def _get(self, params: dict):
        client = self._client
        transport_errors: tuple = (OSError, ValueError)
        if client is None:
            import httpx

            client = httpx
            transport_errors = (httpx.HTTPError, OSError, ValueError)
        else:
            try:
                import httpx

                transport_errors = (httpx.HTTPError, OSError, ValueError)
            except ImportError:
                pass
        last_exc: Exception | None = None
        for _ in range(self.retries + 1):
            try:
                resp = client.get(self.ENDPOINT, params=params, timeout=self.timeout)
                if resp.status_code >= 500:
                    last_exc = DirectionsUnavailable(f"HTTP {resp.status_code}")
                    continue
                return resp.json()
            except transport_errors as exc:
                last_exc = exc
        raise DirectionsUnavailable(str(last_exc))

    def route(self, origin: tuple[float, float], destination: tuple[float, float]) -> Route:
        data = self._get({
            "origin": f"{origin[0]},{origin[1]}",
            "destination": f"{destination[0]},{destination[1]}",
            "mode": "driving",
            "key": self.api_key,
        })
        status = data.get("status")
        if status in ("ZERO_RESULTS", "NOT_FOUND"):
            raise NoRouteFound(status)
        if status != "OK" or not data.get("routes"):
            raise DirectionsUnavailable(status or "no status")
        best = data["routes"][0]
        legs = best.get("legs") or []
        try:
            distance = sum(int(leg["distance"]["value"]) for leg in legs)
            duration = sum(int(leg["duration"]["value"]) for leg in legs)
            encoded = best["overview_polyline"]["points"]
        except (KeyError, TypeError, ValueError) as exc:
            raise DirectionsUnavailable("unexpected response") from exc
        if distance <= 0 or duration <= 0:
            raise NoRouteFound("empty route")
        return Route(encoded, distance, duration)


class OsrmDirections:
    """Road route from an OSRM server: GET /route/v1/driving/{lng},{lat};{lng},{lat}."""

    def __init__(self, base_url: str = "https://router.project-osrm.org", timeout: float = 5.0,
                 retries: int = 1, client=None):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.retries = retries
        self._client = client

    def route(self, origin: tuple[float, float], destination: tuple[float, float]) -> Route:
        from app.integrations.http import get_json

        url = (f"{self.base_url}/route/v1/driving/"
               f"{origin[1]:.6f},{origin[0]:.6f};{destination[1]:.6f},{destination[0]:.6f}")
        try:
            data = get_json(url, {"overview": "full", "geometries": "polyline", "alternatives": "false"},
                            timeout=self.timeout, retries=self.retries, client=self._client)
        except Exception as exc:  # network failure, timeout, bad JSON, 5xx after retry
            raise DirectionsUnavailable(str(exc)) from exc
        code = data.get("code")
        if code in ("NoRoute", "NoSegment"):
            raise NoRouteFound(code)
        if code != "Ok" or not data.get("routes"):
            raise DirectionsUnavailable(code or "no code")
        best = data["routes"][0]
        try:
            distance = int(round(float(best["distance"])))
            duration = int(round(float(best["duration"])))
            encoded = best["geometry"]
        except (KeyError, TypeError, ValueError) as exc:
            raise DirectionsUnavailable("unexpected response") from exc
        if distance <= 0 or duration <= 0 or not isinstance(encoded, str):
            raise NoRouteFound("empty route")
        return Route(encoded, distance, duration)
