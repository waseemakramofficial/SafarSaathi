"""Place search and reverse geocoding for the booking screen (TBD-13 resolved: search via the
backend so the provider/key can change without an app update)."""
from __future__ import annotations

from app.core.errors import AppError, FieldError, validation_error
from app.domain.geo import ServiceArea, valid_coordinate
from app.integrations.places import PlacesProvider, PlacesUnavailable
from app.repositories.base import UnitOfWork
from app.services.auth_service import CurrentUser


class PlacesService:
    def __init__(self, uow: UnitOfWork, places: PlacesProvider):
        self.uow = uow
        self.places = places

    def _area(self) -> ServiceArea:
        return ServiceArea.from_json(self.uow.settings.get("service_area"))

    def search(self, current: CurrentUser, query: str | None, lat: float | None = None,
               lng: float | None = None, limit: int = 8) -> list[dict]:
        q = " ".join((query or "").split())
        errors: list[FieldError] = []
        if not 2 <= len(q) <= 100:
            errors.append(FieldError("q", "Type 2 to 100 characters"))
        if not 1 <= limit <= 10:
            errors.append(FieldError("limit", "limit must be between 1 and 10"))
        near = (lat, lng) if lat is not None and lng is not None else None
        if near and not valid_coordinate(lat, lng):
            errors.append(FieldError("lat", "Invalid coordinates"))
        if errors:
            raise validation_error(errors)
        try:
            return [p.as_dict() for p in self.places.search(q, near, self._area(), limit)]
        except PlacesUnavailable:
            raise AppError(503, "MAPS_UNAVAILABLE", "Place search is not responding. You can tap the map instead.")

    def reverse(self, current: CurrentUser, lat: float | None, lng: float | None) -> dict | None:
        if lat is None or lng is None or not valid_coordinate(lat, lng):
            raise validation_error([FieldError("lat", "Invalid coordinates")])
        try:
            place = self.places.reverse(lat, lng)
        except PlacesUnavailable:
            return None  # the app falls back to "Dropped pin"; not worth an error
        return place.as_dict() if place else None
