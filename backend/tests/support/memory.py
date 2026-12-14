"""In-memory UnitOfWork with the same interface as the SQL one. It also enforces the
uniqueness rules the database enforces, so a service bug that would violate them fails
loudly in tests instead of passing silently."""
from __future__ import annotations

import copy
import uuid
from datetime import datetime
from decimal import Decimal

from app.domain.entities import (AuditLog, DriverProfile, EmergencyContact, FareConfig, Rating,
                                 RefreshToken, Ride, RideOffer, RideStatusChange, SosEvent, User,
                                 VerificationDocument, Vehicle)
from app.domain.enums import DocumentStatus, DocumentType, OfferStatus, RideStatus
from app.domain.geo import ServiceArea


class IntegrityViolation(AssertionError):
    pass


class _Users:
    def __init__(self):
        self.rows: dict[uuid.UUID, User] = {}
        self.roles: dict[uuid.UUID, list[str]] = {}

    def get(self, user_id):
        return self.rows.get(user_id)

    def get_by_mobile(self, mobile_number):
        return next((u for u in self.rows.values() if u.mobile_number == mobile_number), None)

    def email_taken(self, email_lower, exclude_user_id=None):
        return any(u.email and u.email.lower() == email_lower and u.id != exclude_user_id for u in self.rows.values())

    def add(self, user):
        if self.get_by_mobile(user.mobile_number):
            raise IntegrityViolation("users.mobile_number unique")
        if user.email and self.email_taken(user.email.lower()):
            raise IntegrityViolation("users.email unique")
        self.rows[user.id] = user
        self.roles[user.id] = []

    def update(self, user):
        assert user.id in self.rows

    def roles_of(self, user_id):
        return list(self.roles.get(user_id, []))

    def add_role(self, user_id, role):
        if role in self.roles[user_id]:
            raise IntegrityViolation("user_roles PK")
        self.roles[user_id].append(role)

    def count(self):
        return len(self.rows)

    def count_with_role(self, role):
        return sum(1 for r in self.roles.values() if role in r)

    def search(self, q, role, status, offset, limit):
        rows = [u for u in self.rows.values()
                if (not q or q.lower() in u.full_name.lower() or q in u.mobile_number)
                and (role is None or role in self.roles.get(u.id, []))
                and (status is None or u.status == status)]
        rows.sort(key=lambda u: u.created_at, reverse=True)
        return rows[offset:offset + limit], len(rows)


class _Tokens:
    def __init__(self):
        self.rows: dict[uuid.UUID, RefreshToken] = {}

    def add(self, token):
        if any(t.token_hash == token.token_hash for t in self.rows.values()):
            raise IntegrityViolation("token_hash unique")
        self.rows[token.id] = token

    def get_by_hash(self, token_hash):
        return next((t for t in self.rows.values() if t.token_hash == token_hash), None)

    def update(self, token):
        assert token.id in self.rows

    def revoke_all(self, user_id, at: datetime):
        for t in self.rows.values():
            if t.user_id == user_id and t.revoked_at is None:
                t.revoked_at = at


class _Drivers:
    def __init__(self):
        self.profiles: dict[uuid.UUID, DriverProfile] = {}
        self.vehicles: dict[uuid.UUID, Vehicle] = {}

    def get_profile(self, user_id):
        return self.profiles.get(user_id)

    def add_profile(self, profile):
        if profile.user_id in self.profiles:
            raise IntegrityViolation("driver_profiles PK")
        self.profiles[profile.user_id] = profile

    def update_profile(self, profile):
        if profile.is_available and profile.status != "VERIFIED":
            raise IntegrityViolation("ck_available_only_verified")

    def count_by_status(self, status):
        return sum(1 for p in self.profiles.values() if p.status == status)

    def get_active_vehicle(self, driver_id):
        return next((v for v in self.vehicles.values() if v.driver_id == driver_id and v.is_active), None)

    def get_vehicle(self, vehicle_id):
        return self.vehicles.get(vehicle_id)

    def active_registration_exists(self, registration_number):
        return any(v.is_active and v.registration_number == registration_number for v in self.vehicles.values())

    def add_vehicle(self, vehicle):
        if vehicle.is_active and (self.get_active_vehicle(vehicle.driver_id)
                                  or self.active_registration_exists(vehicle.registration_number)):
            raise IntegrityViolation("vehicles partial unique")
        self.vehicles[vehicle.id] = vehicle

    def assignable_candidates(self, ride_id, rider_id, fresh_since):
        uow = self.uow
        busy = {r.driver_id for r in uow.rides.rows.values() if r.status in RideStatus.DRIVER_ACTIVE}
        pending = {o.driver_id for o in uow.offers.rows.values() if o.status == OfferStatus.PENDING}
        offered = {o.driver_id for o in uow.offers.rows.values() if o.ride_id == ride_id}
        return [p for p in self.profiles.values()
                if p.is_available and p.status == "VERIFIED" and p.last_location_at is not None
                and p.last_location_at >= fresh_since and p.user_id not in busy | pending | offered
                and p.user_id != rider_id]

    def count_available(self):
        return sum(1 for p in self.profiles.values() if p.is_available)


class _Documents:
    def __init__(self):
        self.rows: dict[uuid.UUID, VerificationDocument] = {}

    def _check(self):
        latest_keys = set()
        cnic_numbers = set()
        for d in self.rows.values():
            if not d.is_latest:
                continue
            key = (d.vehicle_id,) if d.document_type == DocumentType.VEHICLE_REGISTRATION else (d.user_id, d.document_type)
            if key in latest_keys:
                raise IntegrityViolation(f"two latest documents for {key}")
            latest_keys.add(key)
            if d.document_type == DocumentType.CNIC and d.status in ("PENDING", "APPROVED"):
                if d.document_number in cnic_numbers:
                    raise IntegrityViolation("ux_documents_cnic_in_use")
                cnic_numbers.add(d.document_number)
            if d.status == "REJECTED" and not d.rejection_reason:
                raise IntegrityViolation("ck_doc_rejection_reason")

    def add(self, doc):
        self.rows[doc.id] = doc
        self._check()

    def get(self, doc_id):
        return self.rows.get(doc_id)

    def update(self, doc):
        assert doc.id in self.rows
        self._check()

    def latest(self, user_id, document_type, vehicle_id=None):
        for d in self.rows.values():
            if d.is_latest and d.user_id == user_id and d.document_type == document_type:
                if document_type != DocumentType.VEHICLE_REGISTRATION or d.vehicle_id == vehicle_id:
                    return d
        return None

    def cnic_in_use(self, cnic_number, exclude_user_id):
        return any(d.is_latest and d.document_type == DocumentType.CNIC and d.document_number == cnic_number
                   and d.status in (DocumentStatus.PENDING, DocumentStatus.APPROVED) and d.user_id != exclude_user_id
                   for d in self.rows.values())

    def latest_for_user(self, user_id):
        return [d for d in self.rows.values() if d.user_id == user_id and d.is_latest]

    def queue(self, status, document_type, offset, limit):
        docs = [d for d in self.rows.values()
                if (status is None or d.status == status) and (document_type is None or d.document_type == document_type)]
        docs.sort(key=lambda d: d.submitted_at)
        return docs[offset:offset + limit], len(docs)

    def count_pending(self):
        return sum(1 for d in self.rows.values() if d.is_latest and d.status == DocumentStatus.PENDING)

    def all_for_user(self, user_id):
        return sorted((d for d in self.rows.values() if d.user_id == user_id), key=lambda d: d.submitted_at, reverse=True)


class _Fares:
    def __init__(self):
        self.config: FareConfig | None = FareConfig(id=1, base_fare=Decimal("100.00"), per_km_rate=Decimal("40.00"),
                                                    per_minute_rate=Decimal("5.00"))
        self.history: list[FareConfig] = []

    def active(self):
        return self.config

    def replace_active(self, config):
        if self.config is not None:
            self.config.is_active = False
            self.history.append(self.config)
        config.id = (max([c.id for c in self.history] + [0]) + 1)
        config.is_active = True
        self.config = config
        return config

    def recent(self, limit):
        return ([self.config] if self.config else []) + list(reversed(self.history))[:limit - 1]


class _Settings:
    def __init__(self):
        self.values = {"service_area": ServiceArea.DEFAULT_JSON, "min_trip_distance_m": "100",
                       "driver_search_radius_m": "5000", "offer_timeout_seconds": "30",
                       "max_offers_per_ride": "5", "location_max_age_seconds": "60"}

    def get(self, key):
        return self.values.get(key)

    def all(self):
        return dict(self.values)

    def set(self, key, value, updated_by):
        self.values[key] = value


class _Audit:
    def __init__(self):
        self.rows: list[AuditLog] = []

    def add(self, entry):
        self.rows.append(entry)

    def page(self, offset, limit):
        rows = sorted(self.rows, key=lambda a: a.created_at, reverse=True)
        return rows[offset:offset + limit], len(rows)


def _page(rows, offset, limit):
    return rows[offset:offset + limit], len(rows)


class _Rides:
    def __init__(self):
        self.rows: dict[uuid.UUID, Ride] = {}

    def _check(self):
        riders = [r.rider_id for r in self.rows.values() if r.status in RideStatus.ACTIVE]
        drivers = [r.driver_id for r in self.rows.values() if r.status in RideStatus.DRIVER_ACTIVE]
        if len(riders) != len(set(riders)):
            raise IntegrityViolation("ux_rides_rider_active")
        if len(drivers) != len(set(drivers)):
            raise IntegrityViolation("ux_rides_driver_active")
        for r in self.rows.values():
            if r.status in ("ACCEPTED", "ARRIVED", "STARTED", "COMPLETED") and (r.driver_id is None or r.vehicle_id is None):
                raise IntegrityViolation("ck_rides_assignment")

    def add(self, ride):
        self.rows[ride.id] = ride
        self._check()

    def get(self, ride_id):
        return self.rows.get(ride_id)

    def try_transition(self, ride_id, from_statuses, changes):
        ride = self.rows.get(ride_id)
        if ride is None or ride.status not in from_statuses:
            return False
        for k, v in changes.items():
            setattr(ride, k, v)
        self._check()
        return True

    def active_for_rider(self, rider_id):
        return next((r for r in self.rows.values() if r.rider_id == rider_id and r.status in RideStatus.ACTIVE), None)

    def active_for_driver(self, driver_id):
        return next((r for r in self.rows.values() if r.driver_id == driver_id and r.status in RideStatus.DRIVER_ACTIVE), None)

    def _filter(self, status, since, until):
        return [r for r in self.rows.values() if (status is None or r.status == status)
                and (since is None or r.requested_at >= since) and (until is None or r.requested_at < until)]

    def history(self, user_id, as_role, status, since, until, offset, limit):
        rows = [r for r in self._filter(status, since, until)
                if (r.rider_id == user_id if as_role == "rider" else r.driver_id == user_id)]
        rows.sort(key=lambda r: r.requested_at, reverse=True)
        return _page(rows, offset, limit)

    def page(self, status, since, until, offset, limit):
        rows = sorted(self._filter(status, since, until), key=lambda r: r.requested_at, reverse=True)
        return _page(rows, offset, limit)

    def since(self, since):
        return [r for r in self.rows.values() if r.requested_at >= since]

    def count_since(self, since):
        return len(self.since(since))

    def count_by_status(self):
        out: dict[str, int] = {}
        for r in self.rows.values():
            out[r.status] = out.get(r.status, 0) + 1
        return out


class _Offers:
    def __init__(self):
        self.rows: dict[uuid.UUID, RideOffer] = {}

    def _check(self):
        pend_rides = [o.ride_id for o in self.rows.values() if o.status == OfferStatus.PENDING]
        pend_drivers = [o.driver_id for o in self.rows.values() if o.status == OfferStatus.PENDING]
        pairs = [(o.ride_id, o.driver_id) for o in self.rows.values()]
        if len(pend_rides) != len(set(pend_rides)) or len(pend_drivers) != len(set(pend_drivers)):
            raise IntegrityViolation("one pending offer per ride / driver")
        if len(pairs) != len(set(pairs)):
            raise IntegrityViolation("ux_offer_ride_driver")

    def add(self, offer):
        self.rows[offer.id] = offer
        self._check()

    def get(self, offer_id):
        return self.rows.get(offer_id)

    def try_close(self, offer_id, to_status, at, unexpired_at=None):
        o = self.rows.get(offer_id)
        if o is None or o.status != OfferStatus.PENDING:
            return False
        if unexpired_at is not None and o.expires_at <= unexpired_at:
            return False
        o.status, o.responded_at = to_status, at
        return True

    def pending_for_ride(self, ride_id):
        return next((o for o in self.rows.values() if o.ride_id == ride_id and o.status == OfferStatus.PENDING), None)

    def pending_for_driver(self, driver_id):
        return next((o for o in self.rows.values() if o.driver_id == driver_id and o.status == OfferStatus.PENDING), None)

    def count_for_ride(self, ride_id):
        return sum(1 for o in self.rows.values() if o.ride_id == ride_id)

    def for_ride(self, ride_id):
        return sorted((o for o in self.rows.values() if o.ride_id == ride_id), key=lambda o: o.sequence_no)


class _RideHistory:
    def __init__(self):
        self.rows: list[RideStatusChange] = []

    def add(self, change):
        self.rows.append(change)

    def for_ride(self, ride_id):
        return [c for c in self.rows if c.ride_id == ride_id]


class _Ratings:
    def __init__(self):
        self.rows: list[Rating] = []

    def add(self, rating):
        if self.get(rating.ride_id, rating.rater_id):
            raise IntegrityViolation("ux_ratings_ride_rater")
        self.rows.append(rating)

    def get(self, ride_id, rater_id):
        return next((r for r in self.rows if r.ride_id == ride_id and r.rater_id == rater_id), None)

    def summary_for(self, user_id):
        stars = [r.stars for r in self.rows if r.ratee_id == user_id]
        return (round(sum(stars) / len(stars), 2) if stars else None), len(stars)


class _Contacts:
    def __init__(self):
        self.rows: dict[uuid.UUID, EmergencyContact] = {}

    def for_user(self, user_id):
        return sorted((c for c in self.rows.values() if c.user_id == user_id), key=lambda c: c.created_at)

    def add(self, contact):
        if any(c.user_id == contact.user_id and c.mobile_number == contact.mobile_number for c in self.rows.values()):
            raise IntegrityViolation("ux_contacts_user_mobile")
        self.rows[contact.id] = contact

    def get(self, contact_id):
        return self.rows.get(contact_id)

    def delete(self, contact_id):
        self.rows.pop(contact_id, None)


class _Sos:
    def __init__(self):
        self.rows: dict[uuid.UUID, SosEvent] = {}

    def add(self, event):
        self.rows[event.id] = event

    def get(self, sos_id):
        return self.rows.get(sos_id)

    def update(self, event):
        assert event.id in self.rows

    def page(self, status, offset, limit):
        rows = sorted((e for e in self.rows.values() if status is None or e.status == status),
                      key=lambda e: e.created_at, reverse=True)
        return _page(rows, offset, limit)

    def count_open(self):
        return sum(1 for e in self.rows.values() if e.status == "OPEN")


class MemoryUnitOfWork:
    """Commit snapshots state; rollback restores the last snapshot, like a real transaction."""

    def __init__(self):
        self.users = _Users()
        self.tokens = _Tokens()
        self.drivers = _Drivers()
        self.documents = _Documents()
        self.fares = _Fares()
        self.settings = _Settings()
        self.audit = _Audit()
        self.rides = _Rides()
        self.offers = _Offers()
        self.ride_history = _RideHistory()
        self.ratings = _Ratings()
        self.contacts = _Contacts()
        self.sos = _Sos()
        self.drivers.uow = self
        self.commits = 0
        self._snapshot = self._take()

    _PARTS = ("users", "tokens", "drivers", "documents", "fares", "settings", "audit", "rides", "offers",
              "ride_history", "ratings", "contacts", "sos")

    def commit(self):
        self.commits += 1
        self._snapshot = self._take()

    def _take(self):
        drivers_uow, self.drivers.uow = self.drivers.uow, None  # avoid deep-copying the whole uow via the back-reference
        try:
            return {name: copy.deepcopy(getattr(self, name)) for name in self._PARTS}
        finally:
            self.drivers.uow = drivers_uow

    def rollback(self):
        for name, value in copy.deepcopy(self._snapshot).items():
            setattr(self, name, value)
        self.drivers.uow = self
