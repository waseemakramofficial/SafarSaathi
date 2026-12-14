"""Place search (autocomplete) and reverse geocoding (TBD-13, FR-BKG-01/02 usability).

* PhotonPlaces – Photon (komoot), OpenStreetMap data, no key, supports search-as-you-type.
  The public instance is for light development use; self-host or switch to Google Places
  for the pilot. Results are biased to and filtered by the service area.
* NoPlaces – feature switched off (PLACES_PROVIDER=none).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol

from app.domain.geo import ServiceArea


class PlacesUnavailable(Exception):
    pass


@dataclass(frozen=True)
class Place:
    name: str
    address: str
    latitude: float
    longitude: float

    def as_dict(self) -> dict:
        return {"name": self.name, "address": self.address, "latitude": self.latitude, "longitude": self.longitude}


class PlacesProvider(Protocol):
    def search(self, query: str, near: tuple[float, float] | None, area: ServiceArea, limit: int) -> list[Place]: ...
    def reverse(self, latitude: float, longitude: float) -> Place | None: ...


def _label(props: dict) -> tuple[str, str]:
    """(name, address) from Photon/OSM properties, e.g. ('Centaurus Mall', 'Jinnah Avenue, F-8, Islamabad')."""
    street = " ".join(p for p in (props.get("housenumber"), props.get("street")) if p)
    name = props.get("name") or street or props.get("district") or props.get("city") or "Unnamed place"
    parts: list[str] = []
    for part in (street if street != name else None, props.get("district"), props.get("locality"),
                 props.get("city") or props.get("county")):
        if part and part != name and part not in parts:
            parts.append(part)
    return name, ", ".join(parts)


def parse_photon(data: dict) -> list[Place]:
    places, seen = [], set()
    for feature in data.get("features") or []:
        try:
            lng, lat = feature["geometry"]["coordinates"][:2]
            lat, lng = float(lat), float(lng)
        except (KeyError, TypeError, ValueError):
            continue
        name, address = _label(feature.get("properties") or {})
        key = (name, address)
        if key in seen:
            continue
        seen.add(key)
        places.append(Place(name, address, round(lat, 6), round(lng, 6)))
    return places


class PhotonPlaces:
    def __init__(self, base_url: str = "https://photon.komoot.io", timeout: float = 5.0, client=None):
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self._client = client

    def _get(self, path: str, params: dict) -> dict:
        from app.integrations.http import get_json

        try:
            return get_json(f"{self.base_url}{path}", params, timeout=self.timeout, retries=1, client=self._client)
        except Exception as exc:
            raise PlacesUnavailable(str(exc)) from exc

    def search(self, query, near, area, limit):
        params = {
            "q": query,
            "limit": max(limit * 2, 10),  # ask for extra: some fall outside the service area
            "lang": "en",
            "bbox": f"{area.min_lng},{area.min_lat},{area.max_lng},{area.max_lat}",
        }
        if near:
            params["lat"], params["lon"] = near
        results = [p for p in parse_photon(self._get("/api/", params)) if area.contains(p.latitude, p.longitude)]
        return results[:limit]

    def reverse(self, latitude, longitude):
        found = parse_photon(self._get("/reverse", {"lat": latitude, "lon": longitude, "limit": 1, "lang": "en"}))
        return found[0] if found else None


class NoPlaces:
    def search(self, query, near, area, limit):
        raise PlacesUnavailable("place search is switched off")

    def reverse(self, latitude, longitude):
        return None
