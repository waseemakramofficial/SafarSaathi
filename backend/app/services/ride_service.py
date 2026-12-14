"""Booking, dispatch, ride status, history, ratings and SOS
(FR-BKG-09..13, FR-DRV-04..11, FR-RST-01..09, FR-HST-01..06; proposal §7.6).

Offer expiry is processed lazily: whenever a rider polls a ride or a driver polls offers,
`advance()` closes expired offers with a guarded update and dispatches the next driver
(SDD §9.6 allows expiry detection on poll). Only the poller whose guarded update wins
dispatches, so concurrent polls never create two offers.
"""
from __future__ import annotations

import uuid
from datetime import datetime, timedelta
from decimal import Decimal

from app.core.clock import utcnow
from app.core.errors import AppError, FieldError, conflict, forbidden, not_found, validation_error
from app.domain.entities import Rating, Ride, RideOffer, RideStatusChange, SosEvent
from app.domain.enums import OfferStatus, Role, RideStatus
from app.domain.geo import haversine_m, valid_coordinate
from app.domain.ride_rules import TIMESTAMP_FIELD, actor_allowed, is_allowed
from app.integrations.directions import DirectionsProvider
from app.integrations.storage import StorageProvider
from app.repositories.base import UnitOfWork
from app.services.auth_service import CurrentUser, require_role
from app.services.estimate_service import EstimateService
from app.services.presenters import iso_or_none, ride_object

DEFAULTS = {
    "driver_search_radius_m": 5000,
    "offer_timeout_seconds": 30,
    "max_offers_per_ride": 5,
    "location_max_age_seconds": 60,
}
EMERGENCY_NUMBERS = [{"label": "Police", "number": "15"}, {"label": "Rescue / Ambulance", "number": "1122"}]


def setting_int(uow: UnitOfWork, key: str) -> int:
    raw = uow.settings.get(key)
    try:
        return int(raw) if raw is not None else DEFAULTS[key]
    except ValueError:
        return DEFAULTS[key]


def _uuid(value, what: str = "Ride") -> uuid.UUID:
    try:
        return uuid.UUID(str(value))
    except (ValueError, TypeError):
        raise not_found(f"{what} not found.")


class RideService:
    def __init__(self, uow: UnitOfWork, directions: DirectionsProvider, storage: StorageProvider | None = None,
                 require_cnic: bool = True):
        self.uow = uow
        self.directions = directions
        self.storage = storage
        self.require_cnic = require_cnic

    # ================================================================ booking (FR-BKG-09..13)
    def book(self, current: CurrentUser, pickup: dict, destination: dict) -> dict:
        require_role(current, Role.RIDER)
        if self.uow.rides.active_for_rider(current.id):
            raise conflict("ACTIVE_RIDE_EXISTS", "You already have a ride in progress.")
        # Fare and route are recomputed on the server; any client-supplied fare is ignored (FR-BKG-09).
        est = EstimateService(self.uow, self.directions, self.require_cnic).estimate(current, pickup, destination)
        fare = est["fare"]
        now = utcnow()
        ride = Ride(
            rider_id=current.id, fare_config_id=est["fare_config_id"],
            pickup_latitude=est["pickup"]["latitude"], pickup_longitude=est["pickup"]["longitude"],
            destination_latitude=est["destination"]["latitude"], destination_longitude=est["destination"]["longitude"],
            pickup_address=_clip(est["pickup"].get("address")), destination_address=_clip(est["destination"].get("address")),
            route_polyline=est["route"]["polyline"], distance_meters=est["route"]["distance_meters"],
            duration_seconds=est["route"]["duration_seconds"],
            fare_base=Decimal(str(fare["base"])), fare_distance_charge=Decimal(str(fare["distance_charge"])),
            fare_time_charge=Decimal(str(fare["time_charge"])), fare_total=Decimal(str(fare["total"])),
            requested_at=now, updated_at=now,
        )
        self.uow.rides.add(ride)
        self.uow.ride_history.add(RideStatusChange(ride.id, None, RideStatus.REQUESTED, current.id, now))
        self._dispatch(ride, now)
        self.uow.commit()
        return self._present(self.uow.rides.get(ride.id), current)

    # ================================================================ dispatch (FR-DRV-04..10)
    def _dispatch(self, ride: Ride, now: datetime) -> RideOffer | None:
        """Offer the ride to the nearest assignable driver, or end it as NO_DRIVER_FOUND."""
        offers_made = self.uow.offers.count_for_ride(ride.id)
        if offers_made >= setting_int(self.uow, "max_offers_per_ride"):
            self._no_driver(ride, now)
            return None
        fresh_since = now - timedelta(seconds=setting_int(self.uow, "location_max_age_seconds"))
        radius = setting_int(self.uow, "driver_search_radius_m")
        ranked = []
        for p in self.uow.drivers.assignable_candidates(ride.id, ride.rider_id, fresh_since):
            d = haversine_m(float(p.last_latitude), float(p.last_longitude), ride.pickup_latitude, ride.pickup_longitude)
            if d <= radius:
                ranked.append((d, str(p.user_id), p))
        if not ranked:
            self._no_driver(ride, now)
            return None
        ranked.sort(key=lambda t: (t[0], t[1]))  # nearest first; ties by lowest driver id (FR-DRV-05)
        distance, _, profile = ranked[0]
        offer = RideOffer(ride_id=ride.id, driver_id=profile.user_id, sequence_no=offers_made + 1,
                          distance_to_pickup_m=int(round(distance)), offered_at=now,
                          expires_at=now + timedelta(seconds=setting_int(self.uow, "offer_timeout_seconds")))
        self.uow.offers.add(offer)
        return offer

    def _no_driver(self, ride: Ride, now: datetime) -> None:
        if self.uow.rides.try_transition(ride.id, (RideStatus.REQUESTED,),
                                         {"status": RideStatus.NO_DRIVER_FOUND, "updated_at": now}):
            self.uow.ride_history.add(RideStatusChange(ride.id, RideStatus.REQUESTED, RideStatus.NO_DRIVER_FOUND, None, now))

    def advance(self, ride_id: uuid.UUID) -> None:
        """Close an expired pending offer and move to the next driver (lazy expiry)."""
        now = utcnow()
        offer = self.uow.offers.pending_for_ride(ride_id)
        if offer is None or offer.expires_at > now:
            return
        if self.uow.offers.try_close(offer.id, OfferStatus.EXPIRED, now):
            ride = self.uow.rides.get(ride_id)
            if ride is not None and ride.status == RideStatus.REQUESTED:
                self._dispatch(ride, now)
            self.uow.commit()

    def redispatch_after_close(self, ride_id: uuid.UUID, now: datetime) -> None:
        ride = self.uow.rides.get(ride_id)
        if ride is not None and ride.status == RideStatus.REQUESTED:
            self._dispatch(ride, now)

    # ================================================================ reading rides
    def active(self, current: CurrentUser) -> dict | None:
        ride = self.uow.rides.active_for_rider(current.id) or self.uow.rides.active_for_driver(current.id)
        if ride is None:
            return None
        if ride.status == RideStatus.REQUESTED:
            self.advance(ride.id)
            ride = self.uow.rides.get(ride.id)
        return self._present(ride, current)

    def get(self, current: CurrentUser, ride_id) -> dict:
        ride = self._participant_ride(current, ride_id)
        if ride.status == RideStatus.REQUESTED:
            self.advance(ride.id)
            ride = self.uow.rides.get(ride.id)
        return self._present(ride, current, with_timeline=True)

    def _participant_ride(self, current: CurrentUser, ride_id) -> Ride:
        ride = self.uow.rides.get(_uuid(ride_id))
        if ride is None or current.id not in (ride.rider_id, ride.driver_id):
            raise not_found("Ride not found.")  # 404 also hides rides of other users
        return ride

    # ================================================================ status changes (FR-RST-02..05)
    def cancel(self, current: CurrentUser, ride_id, reason: str | None = None) -> dict:
        ride = self.uow.rides.get(_uuid(ride_id))
        if ride is None:
            raise not_found("Ride not found.")
        if current.id == ride.rider_id:
            role = "rider"
        elif current.id == ride.driver_id:
            role = "driver"
        else:
            raise forbidden(message="Only the rider or the assigned driver can cancel this ride.")
        clean = " ".join((reason or "").split()) or None
        if clean and len(clean) > 200:
            raise validation_error([FieldError("reason", "Reason must be at most 200 characters")])
        if not actor_allowed(ride.status, RideStatus.CANCELLED, role):
            raise conflict("INVALID_STATE_TRANSITION",
                           "This ride can no longer be cancelled." if ride.status not in RideStatus.TERMINAL
                           else "This ride has already ended.")
        now = utcnow()
        if not self.uow.rides.try_transition(ride.id, (ride.status,), {
                "status": RideStatus.CANCELLED, "cancelled_by": current.id, "cancellation_reason": clean,
                "cancelled_at": now, "updated_at": now}):
            raise conflict("INVALID_STATE_TRANSITION", "The ride changed just now. Please refresh.")
        pending = self.uow.offers.pending_for_ride(ride.id)
        if pending:
            self.uow.offers.try_close(pending.id, OfferStatus.CANCELLED, now)
        self.uow.ride_history.add(RideStatusChange(ride.id, ride.status, RideStatus.CANCELLED, current.id, now))
        self.uow.commit()
        return self._present(self.uow.rides.get(ride.id), current)

    def driver_step(self, current: CurrentUser, ride_id, to_status: str) -> dict:
        """ARRIVED, STARTED, COMPLETED – assigned driver only (FR-RST-03)."""
        require_role(current, Role.DRIVER)
        ride = self.uow.rides.get(_uuid(ride_id))
        if ride is None:
            raise not_found("Ride not found.")
        if ride.driver_id != current.id:
            raise forbidden(message="Only the assigned driver can update this ride.")
        if not is_allowed(ride.status, to_status):
            raise conflict("INVALID_STATE_TRANSITION", f"A {ride.status.lower()} ride cannot become {to_status.lower()}.")
        now = utcnow()
        if not self.uow.rides.try_transition(ride.id, (ride.status,), {
                "status": to_status, TIMESTAMP_FIELD[to_status]: now, "updated_at": now}):
            raise conflict("INVALID_STATE_TRANSITION", "The ride changed just now. Please refresh.")
        self.uow.ride_history.add(RideStatusChange(ride.id, ride.status, to_status, current.id, now))
        self.uow.commit()
        return self._present(self.uow.rides.get(ride.id), current)

    # ================================================================ history (FR-HST-01..05)
    def history(self, current: CurrentUser, as_role: str | None, status: str | None, from_date: str | None,
                to_date: str | None, page: int = 1, page_size: int = 20) -> tuple[list[dict], dict]:
        role = as_role or (Role.DRIVER if current.has(Role.DRIVER) and not current.has(Role.RIDER) else Role.RIDER)
        errors: list[FieldError] = []
        if role not in (Role.RIDER, Role.DRIVER) or not current.has(role):
            errors.append(FieldError("role", "Choose rider or driver history for a role you hold"))
        if status is not None and status not in RideStatus.ALL:
            errors.append(FieldError("status", "Unknown status"))
        if page < 1 or not 1 <= page_size <= 50:
            errors.append(FieldError("page_size", "page must be ≥ 1 and page_size 1–50"))
        since, until = _date_range(from_date, to_date, errors)
        if errors:
            raise validation_error(errors)
        rides, total = self.uow.rides.history(current.id, role, status, since, until, (page - 1) * page_size, page_size)
        names: dict = {}
        items = []
        for r in rides:
            other_id = r.driver_id if role == Role.RIDER else r.rider_id
            if other_id and other_id not in names:
                u = self.uow.users.get(other_id)
                names[other_id] = u.full_name if u else None
            items.append({
                "id": str(r.id), "status": r.status, "requested_at": iso_or_none(r.requested_at),
                "pickup_address": r.pickup_address, "destination_address": r.destination_address,
                "distance_meters": r.distance_meters, "duration_seconds": r.duration_seconds,
                "fare_total": float(r.fare_total), "currency": "PKR",
                "counterpart_name": names.get(other_id) if other_id else None,
            })
        return items, {"page": page, "page_size": page_size, "total": total, "role": role}

    # ================================================================ ratings (proposal §7.6)
    def rate(self, current: CurrentUser, ride_id, stars, comment: str | None = None) -> dict:
        ride = self._participant_ride(current, ride_id)
        if ride.status != RideStatus.COMPLETED or ride.driver_id is None:
            raise conflict("INVALID_STATE_TRANSITION", "You can rate only a completed ride.")
        errors: list[FieldError] = []
        if not isinstance(stars, int) or isinstance(stars, bool) or not 1 <= stars <= 5:
            errors.append(FieldError("stars", "Choose 1 to 5 stars"))
        clean = " ".join((comment or "").split()) or None
        if clean and len(clean) > 300:
            errors.append(FieldError("comment", "Comment must be at most 300 characters"))
        if errors:
            raise validation_error(errors)
        if self.uow.ratings.get(ride.id, current.id):
            raise conflict("DUPLICATE_RESOURCE", "You have already rated this ride.")
        is_rider = current.id == ride.rider_id
        rating = Rating(ride_id=ride.id, rater_id=current.id, ratee_id=ride.driver_id if is_rider else ride.rider_id,
                        rater_role=Role.RIDER if is_rider else Role.DRIVER, stars=stars, comment=clean)
        self.uow.ratings.add(rating)
        self.uow.commit()
        return {"ride_id": str(ride.id), "stars": stars, "comment": clean}

    # ================================================================ SOS (proposal §7.6)
    def sos(self, current: CurrentUser, ride_id, latitude=None, longitude=None) -> dict:
        ride = self._participant_ride(current, ride_id)
        if ride.status not in RideStatus.DRIVER_ACTIVE:
            raise conflict("INVALID_STATE_TRANSITION", "SOS is available during an active ride.")
        lat, lng = latitude, longitude
        if lat is not None or lng is not None:
            if not valid_coordinate(lat, lng):
                raise validation_error([FieldError("latitude", "Invalid coordinates")])
        else:
            lat = lng = None
        event = SosEvent(user_id=current.id, ride_id=ride.id, latitude=lat, longitude=lng)
        self.uow.sos.add(event)
        self.uow.commit()
        contacts = [{"name": c.name, "mobile_number": c.mobile_number} for c in self.uow.contacts.for_user(current.id)]
        return {"id": str(event.id), "status": event.status, "created_at": iso_or_none(event.created_at),
                "emergency_numbers": EMERGENCY_NUMBERS, "emergency_contacts": contacts}

    # ================================================================ helpers
    def _present(self, ride: Ride, current: CurrentUser, with_timeline: bool = False) -> dict:
        return ride_object(self.uow, self.storage, ride, viewer_id=current.id, with_timeline=with_timeline)


def _clip(text: str | None, limit: int = 255) -> str | None:
    if not text:
        return None
    return text[:limit]


def _date_range(from_date, to_date, errors) -> tuple[datetime | None, datetime | None]:
    from app.core.clock import PKT
    from datetime import date, time

    def parse(value, field):
        if not value:
            return None
        try:
            return date.fromisoformat(value)
        except ValueError:
            errors.append(FieldError(field, "Use YYYY-MM-DD"))
            return None

    start, end = parse(from_date, "from_date"), parse(to_date, "to_date")
    since = datetime.combine(start, time.min, tzinfo=PKT) if start else None
    until = datetime.combine(end, time.min, tzinfo=PKT) + timedelta(days=1) if end else None
    return since, until
