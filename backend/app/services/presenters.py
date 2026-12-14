"""JSON-ready representations shared by services (SDD §17 response shapes)."""
from __future__ import annotations

from app.core.clock import iso
from app.domain.entities import User, VerificationDocument, Vehicle


def user_public(user: User, roles: list[str]) -> dict:
    return {
        "id": str(user.id),
        "full_name": user.full_name,
        "mobile_number": user.mobile_number,
        "email": user.email,
        "roles": sorted(roles, key=["rider", "driver", "admin"].index),
        "status": user.status,
    }


def vehicle_dict(vehicle: Vehicle | None) -> dict | None:
    if vehicle is None:
        return None
    return {
        "id": str(vehicle.id),
        "registration_number": vehicle.registration_number,
        "make": vehicle.make,
        "model": vehicle.model,
        "color": vehicle.color,
        "manufacture_year": vehicle.manufacture_year,
        "is_active": vehicle.is_active,
    }


def document_receipt(doc: VerificationDocument) -> dict:
    """Response to a submission (201)."""
    return {
        "id": str(doc.id),
        "document_type": doc.document_type,
        "status": doc.status,
        "submitted_at": iso(doc.submitted_at),
    }


def document_status_item(doc: VerificationDocument) -> dict:
    """Owner's view (FR-VER-11). No document numbers are returned (NFR-PRV-01)."""
    return {
        "id": str(doc.id),
        "document_type": doc.document_type,
        "status": doc.status,
        "rejection_reason": doc.rejection_reason,
        "vehicle_id": str(doc.vehicle_id) if doc.vehicle_id else None,
        "submitted_at": iso(doc.submitted_at),
        "reviewed_at": iso(doc.reviewed_at),
    }


def iso_or_none(dt) -> str | None:
    return iso(dt)


def signed_url(storage, path: str | None) -> str | None:
    if not path or storage is None:
        return None
    try:
        return storage.signed_url(path)
    except Exception:  # a broken storage link must never break the ride screen
        return None


def rating_summary(uow, user_id) -> dict:
    average, count = uow.ratings.summary_for(user_id)
    return {"average": average, "count": count}


def ride_object(uow, storage, ride, viewer_id=None, with_timeline: bool = False, admin: bool = False) -> dict:
    """SDD §17.7 ride object. The rider sees the driver's live position while the ride is
    active; nobody sees phone numbers or CNIC (AC-DRV-06)."""
    rider = uow.users.get(ride.rider_id)
    driver = uow.users.get(ride.driver_id) if ride.driver_id else None
    vehicle = uow.drivers.get_vehicle(ride.vehicle_id) if ride.vehicle_id else None
    driver_block = None
    if driver is not None:
        driver_block = {
            "id": str(driver.id), "name": driver.full_name,
            "photo_url": signed_url(storage, driver.profile_photo_path),
            "rating": rating_summary(uow, driver.id),
            "vehicle": {"registration_number": vehicle.registration_number, "make": vehicle.make,
                        "model": vehicle.model, "color": vehicle.color} if vehicle else None,
            "location": None,
        }
        if ride.status in ("ACCEPTED", "ARRIVED", "STARTED"):
            profile = uow.drivers.get_profile(driver.id)
            if profile and profile.last_latitude is not None:
                driver_block["location"] = {"latitude": float(profile.last_latitude),
                                            "longitude": float(profile.last_longitude),
                                            "updated_at": iso(profile.last_location_at)}
    cancelled_role = None
    if ride.cancelled_by:
        cancelled_role = "rider" if ride.cancelled_by == ride.rider_id else (
            "driver" if ride.cancelled_by == ride.driver_id else "admin")
    data = {
        "id": str(ride.id), "status": ride.status,
        "rider": {"id": str(rider.id), "name": rider.full_name, "photo_url": signed_url(storage, rider.profile_photo_path),
                  "rating": rating_summary(uow, rider.id)} if rider else None,
        "driver": driver_block,
        "pickup": {"latitude": float(ride.pickup_latitude), "longitude": float(ride.pickup_longitude),
                   "address": ride.pickup_address},
        "destination": {"latitude": float(ride.destination_latitude), "longitude": float(ride.destination_longitude),
                        "address": ride.destination_address},
        "route": {"polyline": ride.route_polyline, "distance_meters": ride.distance_meters,
                  "duration_seconds": ride.duration_seconds},
        "fare": {"base": float(ride.fare_base), "distance_charge": float(ride.fare_distance_charge),
                 "time_charge": float(ride.fare_time_charge), "total": float(ride.fare_total), "currency": "PKR"},
        "timestamps": {k: iso(getattr(ride, k)) for k in
                       ("requested_at", "accepted_at", "arrived_at", "started_at", "completed_at", "cancelled_at")},
        "cancellation": {"cancelled_by_role": cancelled_role, "reason": ride.cancellation_reason}
        if ride.status == "CANCELLED" else None,
        "my_rating": None,
    }
    if viewer_id is not None:
        mine = uow.ratings.get(ride.id, viewer_id)
        data["my_rating"] = {"stars": mine.stars, "comment": mine.comment} if mine else None
        data["viewer_role"] = "rider" if viewer_id == ride.rider_id else ("driver" if viewer_id == ride.driver_id else None)
    if with_timeline or admin:
        data["status_history"] = [{"from": c.from_status, "to": c.to_status, "at": iso(c.changed_at),
                                   "by_role": ("rider" if c.changed_by == ride.rider_id else
                                               "driver" if c.changed_by and c.changed_by == ride.driver_id else
                                               "system" if c.changed_by is None else "other")}
                                  for c in uow.ride_history.for_ride(ride.id)]
    if admin:
        data["offers"] = []
        for o in uow.offers.for_ride(ride.id):
            d = uow.users.get(o.driver_id)
            data["offers"].append({"id": str(o.id), "sequence_no": o.sequence_no, "driver_name": d.full_name if d else None,
                                   "distance_to_pickup_m": o.distance_to_pickup_m, "status": o.status,
                                   "offered_at": iso(o.offered_at), "expires_at": iso(o.expires_at),
                                   "responded_at": iso(o.responded_at)})
    return data
