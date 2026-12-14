"""Driver availability, location and offers (FR-DRV-01..03, 07..09, 12, 13; AC-DRV-01, 05, 06)."""
from __future__ import annotations

import math
import uuid

from app.core.clock import iso, today_pkt, utcnow
from app.core.errors import FieldError, conflict, forbidden, not_found, validation_error
from app.domain.entities import RideStatusChange
from app.domain.enums import DocumentStatus, DocumentType, DriverStatus, OfferStatus, Role, RideStatus
from app.domain.geo import valid_coordinate
from app.repositories.base import UnitOfWork
from app.services.auth_service import CurrentUser, require_role
from app.services.presenters import rating_summary
from app.services.ride_service import RideService


class DriverService:
    def __init__(self, uow: UnitOfWork, rides: RideService):
        self.uow = uow
        self.rides = rides

    def _profile(self, current: CurrentUser):
        require_role(current, Role.DRIVER)
        profile = self.uow.drivers.get_profile(current.id)
        if profile is None:
            raise forbidden(message="Driver profile not found.")
        return profile

    # ---------------------------------------------------------------- availability (FR-DRV-01, 02)
    def status(self, current: CurrentUser) -> dict:
        profile = self._profile(current)
        return {"is_available": profile.is_available, "driver_status": profile.status,
                "last_location_at": iso(profile.last_location_at), "rating": rating_summary(self.uow, current.id)}

    def set_availability(self, current: CurrentUser, is_available) -> dict:
        profile = self._profile(current)
        if not isinstance(is_available, bool):
            raise validation_error([FieldError("is_available", "Must be true or false")])
        now = utcnow()
        if is_available:
            if profile.status != DriverStatus.VERIFIED:
                raise forbidden("DRIVER_NOT_VERIFIED", "Only verified drivers can go online.")
            licence = self.uow.documents.latest(current.id, DocumentType.DRIVING_LICENCE)
            if licence is None or licence.status != DocumentStatus.APPROVED or (
                    licence.expiry_date is not None and licence.expiry_date <= today_pkt()):
                raise forbidden("LICENCE_EXPIRED", "Your driving licence has expired. Please submit a new one.")
            if self.uow.rides.active_for_driver(current.id):
                raise conflict("ACTIVE_RIDE_EXISTS", "Finish your current ride first.")
        else:
            self._release_pending_offer(current.id, now)
        profile.is_available = is_available
        profile.updated_at = now
        self.uow.drivers.update_profile(profile)
        self.uow.commit()
        return {"is_available": is_available}

    def go_offline_quietly(self, user_id: uuid.UUID) -> None:
        """FR-DRV-12: logging out sets the driver unavailable (no errors raised)."""
        profile = self.uow.drivers.get_profile(user_id)
        if profile is not None and profile.is_available:
            now = utcnow()
            self._release_pending_offer(user_id, now)
            profile.is_available = False
            profile.updated_at = now
            self.uow.drivers.update_profile(profile)

    def _release_pending_offer(self, driver_id: uuid.UUID, now) -> None:
        offer = self.uow.offers.pending_for_driver(driver_id)
        if offer and self.uow.offers.try_close(offer.id, OfferStatus.REJECTED, now):
            self.rides.redispatch_after_close(offer.ride_id, now)

    # ---------------------------------------------------------------- location (FR-DRV-03)
    def update_location(self, current: CurrentUser, latitude, longitude) -> None:
        profile = self._profile(current)
        if not valid_coordinate(latitude, longitude):
            raise validation_error([FieldError("latitude", "Invalid coordinates")])
        if not profile.is_available and not self.uow.rides.active_for_driver(current.id):
            raise conflict("DRIVER_NOT_AVAILABLE", "Go online before sending your location.")
        now = utcnow()
        profile.last_latitude, profile.last_longitude, profile.last_location_at = latitude, longitude, now
        profile.updated_at = now
        self.uow.drivers.update_profile(profile)
        self.uow.commit()

    # ---------------------------------------------------------------- offers (FR-DRV-07..09, 13)
    def current_offer(self, current: CurrentUser) -> dict | None:
        self._profile(current)
        offer = self.uow.offers.pending_for_driver(current.id)
        if offer is None:
            return None
        now = utcnow()
        if offer.expires_at <= now:
            self.rides.advance(offer.ride_id)  # expire it and offer the next driver
            return None
        ride = self.uow.rides.get(offer.ride_id)
        rider = self.uow.users.get(ride.rider_id)
        return {
            "offer_id": str(offer.id), "ride_id": str(ride.id), "expires_at": iso(offer.expires_at),
            "seconds_remaining": max(0, math.ceil((offer.expires_at - now).total_seconds())),
            "rider_first_name": (rider.full_name.split()[0] if rider else None),  # no phone or CNIC (AC-DRV-06)
            "rider_rating": rating_summary(self.uow, ride.rider_id),
            "pickup": {"latitude": float(ride.pickup_latitude), "longitude": float(ride.pickup_longitude),
                       "address": ride.pickup_address},
            "destination": {"latitude": float(ride.destination_latitude),
                            "longitude": float(ride.destination_longitude), "address": ride.destination_address},
            "distance_to_pickup_m": offer.distance_to_pickup_m, "trip_distance_m": ride.distance_meters,
            "trip_duration_s": ride.duration_seconds, "route_polyline": ride.route_polyline,
            "fare_total": float(ride.fare_total), "currency": "PKR",
        }

    def _own_offer(self, current: CurrentUser, offer_id):
        self._profile(current)
        try:
            oid = uuid.UUID(str(offer_id))
        except (ValueError, TypeError):
            raise not_found("Offer not found.")
        offer = self.uow.offers.get(oid)
        if offer is None or offer.driver_id != current.id:
            raise not_found("Offer not found.")
        return offer

    def accept(self, current: CurrentUser, offer_id) -> dict:
        """FR-DRV-08: guarded update – exactly one of two racing actions succeeds (AC-DRV-05)."""
        offer = self._own_offer(current, offer_id)
        now = utcnow()
        if offer.status != OfferStatus.PENDING:
            raise conflict("OFFER_NOT_AVAILABLE", "This request is no longer available.")
        if offer.expires_at <= now:
            self.rides.advance(offer.ride_id)
            raise conflict("OFFER_EXPIRED", "This request has expired.")
        vehicle = self.uow.drivers.get_active_vehicle(current.id)
        if vehicle is None:
            raise conflict("NO_VEHICLE", "Register your vehicle first.")
        if self.uow.rides.active_for_driver(current.id):
            raise conflict("ACTIVE_RIDE_EXISTS", "Finish your current ride first.")
        # 1) the contested resource: the ride must still be REQUESTED
        if not self.uow.rides.try_transition(offer.ride_id, (RideStatus.REQUESTED,), {
                "status": RideStatus.ACCEPTED, "driver_id": current.id, "vehicle_id": vehicle.id,
                "accepted_at": now, "updated_at": now}):
            self.uow.offers.try_close(offer.id, OfferStatus.CANCELLED, now)
            self.uow.commit()
            raise conflict("OFFER_NOT_AVAILABLE", "The rider cancelled or the ride was already taken.")
        # 2) the offer must still be pending and unexpired; otherwise undo everything
        if not self.uow.offers.try_close(offer.id, OfferStatus.ACCEPTED, now, unexpired_at=now):
            self.uow.rollback()
            raise conflict("OFFER_EXPIRED", "This request has expired.")
        self.uow.ride_history.add(RideStatusChange(offer.ride_id, RideStatus.REQUESTED, RideStatus.ACCEPTED, current.id, now))
        self.uow.commit()
        return self.rides._present(self.uow.rides.get(offer.ride_id), current)

    def reject(self, current: CurrentUser, offer_id, reason: str | None = None) -> None:
        offer = self._own_offer(current, offer_id)
        now = utcnow()
        if not self.uow.offers.try_close(offer.id, OfferStatus.REJECTED, now):
            raise conflict("OFFER_NOT_AVAILABLE", "This request is no longer pending.")
        self.rides.redispatch_after_close(offer.ride_id, now)  # next nearest driver (FR-DRV-09)
        self.uow.commit()
