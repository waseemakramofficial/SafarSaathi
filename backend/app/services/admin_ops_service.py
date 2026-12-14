"""Admin operations: users, rides, fares, settings, audit log, analytics, SOS (FR-ADM-08..13; proposal §7.5)."""
from __future__ import annotations

import json
import uuid
from datetime import timedelta
from decimal import Decimal, InvalidOperation

from app.core.clock import PKT, iso, start_of_today_pkt_utc, utcnow
from app.core.errors import AppError, FieldError, conflict, not_found, validation_error
from app.domain import validators as v
from app.domain.entities import AuditLog, FareConfig
from app.domain.enums import DocumentStatus, DriverStatus, Role, RideStatus, SosStatus, UserStatus
from app.domain.geo import ServiceArea
from app.integrations.storage import StorageProvider
from app.repositories.base import UnitOfWork
from app.services.auth_service import CurrentUser, require_role
from app.services.presenters import rating_summary, ride_object, signed_url, vehicle_dict
from app.services.ride_service import _date_range

# Settings an admin may change, with their validation range (FR-ADM-12).
EDITABLE_SETTINGS: dict[str, tuple[int, int, str]] = {
    "driver_search_radius_m": (500, 20000, "Driver search radius (m)"),
    "offer_timeout_seconds": (10, 120, "Offer timeout (s)"),
    "max_offers_per_ride": (1, 10, "Max offers per ride"),
    "location_max_age_seconds": (15, 600, "Driver location max age (s)"),
    "min_trip_distance_m": (50, 5000, "Minimum trip distance (m)"),
}


def _uuid(value, what: str) -> uuid.UUID:
    try:
        return uuid.UUID(str(value))
    except (ValueError, TypeError):
        raise not_found(f"{what} not found.")


def _pagination(page: int, page_size: int) -> None:
    errors: list[FieldError] = []
    v.check_pagination(page, page_size, errors)
    if errors:
        raise validation_error(errors)


class AdminOpsService:
    def __init__(self, uow: UnitOfWork, storage: StorageProvider | None = None):
        self.uow = uow
        self.storage = storage

    def _audit(self, admin: CurrentUser, action: str, target_type: str, target_id, details: dict | None = None):
        self.uow.audit.add(AuditLog(admin_id=admin.id, action=action, target_type=target_type,
                                    target_id=str(target_id) if target_id is not None else None, details=details))

    # ================================================================ users (FR-ADM-08, 09)
    def users(self, admin: CurrentUser, q: str | None, role: str | None, status: str | None,
              page: int = 1, page_size: int = 20) -> tuple[list[dict], dict]:
        require_role(admin, Role.ADMIN)
        _pagination(page, page_size)
        errors: list[FieldError] = []
        if role is not None and role not in (Role.RIDER, Role.DRIVER, Role.ADMIN):
            errors.append(FieldError("role", "Unknown role"))
        if status is not None and status not in (UserStatus.ACTIVE, UserStatus.SUSPENDED):
            errors.append(FieldError("status", "Unknown status"))
        if errors:
            raise validation_error(errors)
        q = (q or "").strip()[:50] or None
        users, total = self.uow.users.search(q, role, status, (page - 1) * page_size, page_size)
        items = []
        for u in users:
            profile = self.uow.drivers.get_profile(u.id)
            items.append({"id": str(u.id), "full_name": u.full_name, "mobile_number": u.mobile_number,
                          "roles": self.uow.users.roles_of(u.id), "status": u.status,
                          "driver_status": profile.status if profile else None,
                          "created_at": iso(u.created_at), "last_login_at": iso(u.last_login_at)})
        return items, {"page": page, "page_size": page_size, "total": total}

    def user_detail(self, admin: CurrentUser, user_id) -> dict:
        require_role(admin, Role.ADMIN)
        user = self.uow.users.get(_uuid(user_id, "User"))
        if user is None:
            raise not_found("User not found.")
        profile = self.uow.drivers.get_profile(user.id)
        rider_rides, rider_total = self.uow.rides.history(user.id, Role.RIDER, None, None, None, 0, 5)
        driver_rides, driver_total = self.uow.rides.history(user.id, Role.DRIVER, None, None, None, 0, 5)
        recent = sorted(rider_rides + driver_rides, key=lambda r: r.requested_at, reverse=True)[:5]
        return {
            "id": str(user.id), "full_name": user.full_name, "mobile_number": user.mobile_number,
            "email": user.email, "status": user.status, "roles": self.uow.users.roles_of(user.id),
            "photo_url": signed_url(self.storage, user.profile_photo_path),
            "created_at": iso(user.created_at), "last_login_at": iso(user.last_login_at),
            "rating": rating_summary(self.uow, user.id),
            "driver": {"status": profile.status, "is_available": profile.is_available,
                       "vehicle": vehicle_dict(self.uow.drivers.get_active_vehicle(user.id))} if profile else None,
            "documents": [{"id": str(d.id), "document_type": d.document_type, "status": d.status,
                           "submitted_at": iso(d.submitted_at), "is_latest": d.is_latest}
                          for d in self.uow.documents.all_for_user(user.id)],
            "rides": {"as_rider": rider_total, "as_driver": driver_total,
                      "recent": [{"id": str(r.id), "status": r.status, "requested_at": iso(r.requested_at),
                                  "fare_total": float(r.fare_total)} for r in recent]},
        }

    def set_user_status(self, admin: CurrentUser, user_id, status: str | None, reason: str | None) -> dict:
        require_role(admin, Role.ADMIN)
        user = self.uow.users.get(_uuid(user_id, "User"))
        if user is None:
            raise not_found("User not found.")
        errors: list[FieldError] = []
        if status not in (UserStatus.ACTIVE, UserStatus.SUSPENDED):
            errors.append(FieldError("status", "Choose ACTIVE or SUSPENDED"))
        clean = " ".join((reason or "").split()) or None
        if status == UserStatus.SUSPENDED and (clean is None or len(clean) < 5):
            errors.append(FieldError("reason", "Give a reason of at least 5 characters"))
        if clean and len(clean) > 500:
            errors.append(FieldError("reason", "At most 500 characters"))
        if errors:
            raise validation_error(errors)
        if user.id == admin.id:
            raise conflict("CANNOT_CHANGE_SELF", "You cannot change your own account status.")
        if status == UserStatus.SUSPENDED and (self.uow.rides.active_for_driver(user.id)
                                               or self.uow.rides.active_for_rider(user.id)):
            raise conflict("ACTIVE_RIDE_EXISTS", "This user has a ride in progress. Try again after it ends.")
        if user.status == status:
            return {"id": str(user.id), "status": user.status}
        now = utcnow()
        old = user.status
        user.status, user.updated_at = status, now
        self.uow.users.update(user)
        if status == UserStatus.SUSPENDED:
            self.uow.tokens.revoke_all(user.id, now)  # signed out everywhere (FR-ADM-09)
            profile = self.uow.drivers.get_profile(user.id)
            if profile and profile.is_available:
                profile.is_available, profile.updated_at = False, now
                self.uow.drivers.update_profile(profile)
        self._audit(admin, "USER_SUSPENDED" if status == UserStatus.SUSPENDED else "USER_REACTIVATED", "user",
                    user.id, {"from": old, "to": status, "reason": clean})
        self.uow.commit()
        return {"id": str(user.id), "status": user.status}

    # ================================================================ rides (FR-ADM-10, 11)
    def rides(self, admin: CurrentUser, status: str | None, from_date: str | None, to_date: str | None,
              page: int = 1, page_size: int = 20) -> tuple[list[dict], dict]:
        require_role(admin, Role.ADMIN)
        _pagination(page, page_size)
        errors: list[FieldError] = []
        if status is not None and status not in RideStatus.ALL:
            errors.append(FieldError("status", "Unknown status"))
        since, until = _date_range(from_date, to_date, errors)
        if errors:
            raise validation_error(errors)
        rides, total = self.uow.rides.page(status, since, until, (page - 1) * page_size, page_size)
        names: dict = {}

        def name(uid):
            if uid is None:
                return None
            if uid not in names:
                u = self.uow.users.get(uid)
                names[uid] = u.full_name if u else None
            return names[uid]

        items = [{"id": str(r.id), "status": r.status, "requested_at": iso(r.requested_at),
                  "rider_name": name(r.rider_id), "driver_name": name(r.driver_id),
                  "pickup_address": r.pickup_address, "destination_address": r.destination_address,
                  "distance_meters": r.distance_meters, "fare_total": float(r.fare_total), "currency": "PKR"}
                 for r in rides]
        return items, {"page": page, "page_size": page_size, "total": total}

    def ride_detail(self, admin: CurrentUser, ride_id) -> dict:
        require_role(admin, Role.ADMIN)
        ride = self.uow.rides.get(_uuid(ride_id, "Ride"))
        if ride is None:
            raise not_found("Ride not found.")
        return ride_object(self.uow, self.storage, ride, admin=True)

    # ================================================================ fares (FR-ADM-12, AC-BKG-05)
    def fare_config(self, admin: CurrentUser) -> dict:
        require_role(admin, Role.ADMIN)
        return {"active": _fare(self.uow.fares.active()), "history": [_fare(f) for f in self.uow.fares.recent(10)]}

    def set_fare_config(self, admin: CurrentUser, base_fare, per_km_rate, per_minute_rate, minimum_fare=None) -> dict:
        require_role(admin, Role.ADMIN)
        errors: list[FieldError] = []

        def money(value, field, lo, hi, optional=False):
            if value is None and optional:
                return None
            try:
                d = Decimal(str(value)).quantize(Decimal("0.01"))
            except (InvalidOperation, ValueError, TypeError):
                errors.append(FieldError(field, "Enter a number"))
                return None
            if not Decimal(lo) <= d <= Decimal(hi):
                errors.append(FieldError(field, f"Must be between {lo} and {hi}"))
            return d

        base = money(base_fare, "base_fare", 0, 2000)
        km = money(per_km_rate, "per_km_rate", 1, 500)
        minute = money(per_minute_rate, "per_minute_rate", 0, 100)
        minimum = money(minimum_fare, "minimum_fare", 0, 5000, optional=True)
        if errors:
            raise validation_error(errors)
        old = self.uow.fares.active()
        new = self.uow.fares.replace_active(FareConfig(id=0, base_fare=base, per_km_rate=km, per_minute_rate=minute,
                                                       minimum_fare=minimum, created_by=admin.id))
        self._audit(admin, "FARE_CONFIG_CHANGED", "fare_config", new.id,
                    {"from": _fare(old) if old else None, "to": _fare(new)})
        self.uow.commit()
        return _fare(new)  # only new bookings use it; existing rides keep their stored fare (AC-BKG-05)

    # ================================================================ settings (FR-ADM-12)
    def settings(self, admin: CurrentUser) -> dict:
        require_role(admin, Role.ADMIN)
        values = self.uow.settings.all()
        return {"editable": [{"key": k, "label": label, "value": int(values.get(k) or 0), "min": lo, "max": hi}
                             for k, (lo, hi, label) in EDITABLE_SETTINGS.items()],
                "service_area": json.loads(ServiceArea.DEFAULT_JSON if not values.get("service_area")
                                           else values["service_area"])}

    def set_settings(self, admin: CurrentUser, changes: dict | None) -> dict:
        require_role(admin, Role.ADMIN)
        if not isinstance(changes, dict) or not changes:
            raise validation_error([FieldError("settings", "Nothing to change")])
        errors: list[FieldError] = []
        clean: dict[str, int] = {}
        for key, value in changes.items():
            if key not in EDITABLE_SETTINGS:
                errors.append(FieldError(key, "This setting cannot be changed here"))
                continue
            lo, hi, _ = EDITABLE_SETTINGS[key]
            if not isinstance(value, int) or isinstance(value, bool) or not lo <= value <= hi:
                errors.append(FieldError(key, f"Must be a whole number from {lo} to {hi}"))
                continue
            clean[key] = value
        if errors:
            raise validation_error(errors)
        before = self.uow.settings.all()
        for key, value in clean.items():
            self.uow.settings.set(key, str(value), admin.id)
        self._audit(admin, "SETTINGS_CHANGED", "app_settings", None,
                    {k: {"from": before.get(k), "to": str(val)} for k, val in clean.items()})
        self.uow.commit()
        return self.settings(admin)

    # ================================================================ audit log (FR-ADM-13)
    def audit_logs(self, admin: CurrentUser, page: int = 1, page_size: int = 20) -> tuple[list[dict], dict]:
        require_role(admin, Role.ADMIN)
        _pagination(page, page_size)
        rows, total = self.uow.audit.page((page - 1) * page_size, page_size)
        names: dict = {}
        items = []
        for a in rows:
            if a.admin_id not in names:
                u = self.uow.users.get(a.admin_id)
                names[a.admin_id] = u.full_name if u else None
            items.append({"admin_name": names[a.admin_id], "action": a.action, "target_type": a.target_type,
                          "target_id": a.target_id, "details": a.details, "created_at": iso(a.created_at)})
        return items, {"page": page, "page_size": page_size, "total": total}

    # ================================================================ analytics (proposal §7.5)
    def analytics(self, admin: CurrentUser, days: int = 14) -> dict:
        require_role(admin, Role.ADMIN)
        days = max(1, min(int(days), 60))
        start = start_of_today_pkt_utc() - timedelta(days=days - 1)
        rides = self.uow.rides.since(start)
        per_day = {(start + timedelta(days=i)).astimezone(PKT).date().isoformat(): {"total": 0, "completed": 0,
                                                                                    "cancelled": 0}
                   for i in range(days)}
        for r in rides:
            key = r.requested_at.astimezone(PKT).date().isoformat()
            if key in per_day:
                per_day[key]["total"] += 1
                if r.status == RideStatus.COMPLETED:
                    per_day[key]["completed"] += 1
                elif r.status == RideStatus.CANCELLED:
                    per_day[key]["cancelled"] += 1
        finished = [r for r in rides if r.status in RideStatus.TERMINAL]
        completed = [r for r in rides if r.status == RideStatus.COMPLETED]

        def rate(n):
            return round(100 * n / len(finished), 1) if finished else None

        return {
            "days": days,
            "rides_per_day": [{"date": d, **c} for d, c in per_day.items()],
            "total_rides": len(rides),
            "completion_rate": rate(len(completed)),
            "cancellation_rate": rate(sum(1 for r in finished if r.status == RideStatus.CANCELLED)),
            "no_driver_rate": rate(sum(1 for r in finished if r.status == RideStatus.NO_DRIVER_FOUND)),
            "average_fare": round(float(sum(r.fare_total for r in completed) / len(completed)), 2) if completed else None,
            "revenue_completed": float(sum(r.fare_total for r in completed)),
            "average_distance_km": round(sum(r.distance_meters for r in completed) / len(completed) / 1000, 2)
            if completed else None,
            "drivers_online": self.uow.drivers.count_available(),
            "open_sos": self.uow.sos.count_open(),
        }

    # ================================================================ SOS
    def sos_list(self, admin: CurrentUser, status: str | None = None, page: int = 1,
                 page_size: int = 20) -> tuple[list[dict], dict]:
        require_role(admin, Role.ADMIN)
        _pagination(page, page_size)
        if status is not None and status not in (SosStatus.OPEN, SosStatus.RESOLVED):
            raise validation_error([FieldError("status", "Unknown status")])
        rows, total = self.uow.sos.page(status, (page - 1) * page_size, page_size)
        items = []
        for e in rows:
            u = self.uow.users.get(e.user_id)
            ride = self.uow.rides.get(e.ride_id) if e.ride_id else None
            role = None
            if ride is not None:
                role = "rider" if ride.rider_id == e.user_id else "driver"
            items.append({"id": str(e.id), "status": e.status, "created_at": iso(e.created_at),
                          "user_name": u.full_name if u else None, "user_mobile": u.mobile_number if u else None,
                          "raised_by_role": role, "ride_id": str(e.ride_id) if e.ride_id else None,
                          "ride_status": ride.status if ride else None,
                          "location": {"latitude": e.latitude, "longitude": e.longitude}
                          if e.latitude is not None else None,
                          "note": e.note, "resolved_at": iso(e.resolved_at)})
        return items, {"page": page, "page_size": page_size, "total": total}

    def resolve_sos(self, admin: CurrentUser, sos_id, note: str | None) -> dict:
        require_role(admin, Role.ADMIN)
        event = self.uow.sos.get(_uuid(sos_id, "SOS alert"))
        if event is None:
            raise not_found("SOS alert not found.")
        if event.status == SosStatus.RESOLVED:
            raise conflict("ALREADY_RESOLVED", "This alert is already resolved.")
        clean = " ".join((note or "").split()) or None
        if clean is None or len(clean) < 3 or len(clean) > 500:
            raise validation_error([FieldError("note", "Write what was done (3–500 characters)")])
        now = utcnow()
        event.status, event.note, event.resolved_by, event.resolved_at = SosStatus.RESOLVED, clean, admin.id, now
        self.uow.sos.update(event)
        self._audit(admin, "SOS_RESOLVED", "sos_event", event.id, {"note": clean})
        self.uow.commit()
        return {"id": str(event.id), "status": event.status, "resolved_at": iso(now)}


def _fare(f: FareConfig | None) -> dict | None:
    if f is None:
        return None
    return {"id": f.id, "base_fare": float(f.base_fare), "per_km_rate": float(f.per_km_rate),
            "per_minute_rate": float(f.per_minute_rate),
            "minimum_fare": float(f.minimum_fare) if f.minimum_fare is not None else None,
            "currency": f.currency, "is_active": f.is_active, "created_at": iso(f.created_at)}
