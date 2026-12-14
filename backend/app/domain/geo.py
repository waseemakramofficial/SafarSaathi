"""Coordinates, great-circle distance and the service area (FR-BKG-03)."""
from __future__ import annotations

import json
import math
from dataclasses import dataclass

EARTH_RADIUS_M = 6_371_008.8


def valid_coordinate(lat: float, lng: float) -> bool:
    return (isinstance(lat, (int, float)) and isinstance(lng, (int, float))
            and not isinstance(lat, bool) and not isinstance(lng, bool)
            and math.isfinite(lat) and math.isfinite(lng)
            and -90 <= lat <= 90 and -180 <= lng <= 180)


def haversine_m(lat1: float, lng1: float, lat2: float, lng2: float) -> float:
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lng2 - lng1)
    a = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * EARTH_RADIUS_M * math.asin(math.sqrt(a))


@dataclass(frozen=True)
class ServiceArea:
    """Bounding box (TBD-11 baseline). A polygon can replace this later behind contains()."""
    min_lat: float
    max_lat: float
    min_lng: float
    max_lng: float

    DEFAULT_JSON = '{"type":"bbox","min_lat":33.45,"max_lat":33.80,"min_lng":72.80,"max_lng":73.30}'

    @classmethod
    def from_json(cls, raw: str | None) -> "ServiceArea":
        data = json.loads(raw or cls.DEFAULT_JSON)
        return cls(float(data["min_lat"]), float(data["max_lat"]), float(data["min_lng"]), float(data["max_lng"]))

    def contains(self, lat: float, lng: float) -> bool:
        return self.min_lat <= lat <= self.max_lat and self.min_lng <= lng <= self.max_lng
