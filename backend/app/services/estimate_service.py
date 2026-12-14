"""Route and fare estimate (FR-BKG-01..08, 13; FR-VER-10 baseline; SDD §9.5)."""
from __future__ import annotations

from app.core.errors import AppError, FieldError, forbidden, maps_unavailable, validation_error
from app.domain.enums import DocumentStatus, DocumentType, Role
from app.domain.fare import FareRates, calculate_fare
from app.domain.geo import ServiceArea, haversine_m, valid_coordinate
from app.integrations.directions import DirectionsProvider, DirectionsUnavailable, NoRouteFound
from app.repositories.base import UnitOfWork
from app.services.auth_service import CurrentUser, require_role

DEFAULT_MIN_TRIP_M = 100


class EstimateService:
    def __init__(self, uow: UnitOfWork, directions: DirectionsProvider, require_cnic: bool = True):
        self.uow = uow
        self.directions = directions
        self.require_cnic = require_cnic

    def estimate(self, current: CurrentUser, pickup: dict, destination: dict) -> dict:
        require_role(current, Role.RIDER)
        if self.require_cnic:
            cnic = self.uow.documents.latest(current.id, DocumentType.CNIC)
            if cnic is None or cnic.status != DocumentStatus.APPROVED:
                raise forbidden("CNIC_NOT_APPROVED", "Your CNIC must be approved before you can book a ride.")

        p_lat, p_lng = pickup.get("latitude"), pickup.get("longitude")
        d_lat, d_lng = destination.get("latitude"), destination.get("longitude")
        errors: list[FieldError] = []
        if not valid_coordinate(p_lat, p_lng):
            errors.append(FieldError("pickup", "Invalid pickup coordinates"))
        if not valid_coordinate(d_lat, d_lng):
            errors.append(FieldError("destination", "Invalid destination coordinates"))
        if errors:
            raise validation_error(errors)

        area = ServiceArea.from_json(self.uow.settings.get("service_area"))
        outside = [FieldError(name, "This location is outside Islamabad and Rawalpindi")
                   for name, (lat, lng) in (("pickup", (p_lat, p_lng)), ("destination", (d_lat, d_lng)))
                   if not area.contains(lat, lng)]
        if outside:
            raise AppError(422, "OUTSIDE_SERVICE_AREA", "SafarSaathi currently serves Islamabad and Rawalpindi only.", outside)

        min_trip = int(self.uow.settings.get("min_trip_distance_m") or DEFAULT_MIN_TRIP_M)
        if haversine_m(p_lat, p_lng, d_lat, d_lng) < min_trip:
            raise AppError(422, "TRIP_TOO_SHORT", f"Pickup and destination must be at least {min_trip} m apart.",
                           [FieldError("destination", f"Must be at least {min_trip} m from pickup")])

        fare_config = self.uow.fares.active()
        if fare_config is None:
            raise AppError(503, "FARE_NOT_CONFIGURED", "Fares are not configured yet. Please try later.")

        try:
            route = self.directions.route((p_lat, p_lng), (d_lat, d_lng))
        except NoRouteFound:
            raise AppError(422, "VALIDATION_ERROR", "No driving route was found between these points.",
                           [FieldError("destination", "No driving route found")])
        except DirectionsUnavailable:
            raise maps_unavailable()

        fare = calculate_fare(route.distance_meters, route.duration_seconds, FareRates(
            fare_config.base_fare, fare_config.per_km_rate, fare_config.per_minute_rate,
            fare_config.minimum_fare, fare_config.currency))
        return {
            "pickup": {"latitude": p_lat, "longitude": p_lng, "address": pickup.get("address")},
            "destination": {"latitude": d_lat, "longitude": d_lng, "address": destination.get("address")},
            "route": {"polyline": route.polyline, "distance_meters": route.distance_meters,
                      "duration_seconds": route.duration_seconds},
            "fare": fare.as_dict(),
            "fare_config_id": fare_config.id,
        }
