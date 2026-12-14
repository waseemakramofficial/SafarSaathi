"""Increment 1b through the service layer: booking, dispatch, offers, trip states, history,
ratings, SOS (AC-BKG-05/06, AC-DRV-01..06, AC-RST-01, FR-HST-01..05)."""
from datetime import timedelta
from decimal import Decimal

import pytest

from app.core import clock
from app.core.clock import today_pkt, utcnow
from app.core.errors import AppError
from app.services.driver_service import DriverService
from app.services.ride_service import RideService
from tests.support.fakes import jpeg, png

FUTURE = (today_pkt() + timedelta(days=365)).isoformat()
PICKUP = {"latitude": 33.6938, "longitude": 73.0652, "address": "F-7 Markaz"}
DEST = {"latitude": 33.6519, "longitude": 73.0849, "address": "Saddar"}


def err(fn, *a, **kw) -> AppError:
    with pytest.raises(AppError) as e:
        fn(*a, **kw)
    return e.value


@pytest.fixture
def svc(world):
    rides = RideService(world.uow, world.directions, world.storage)
    return rides, DriverService(world.uow, rides)


@pytest.fixture
def admin(world):
    return world.new_admin()


def approved_rider(world, admin, name="Ayesha Khan"):
    me = world.new_rider(name)
    c = world.verification.submit_cnic(me, f"37405{1000000 + world._n:07d}1", jpeg("front_image"), png("back_image"))
    world.admin_svc.approve(admin, c["id"])
    return world.auth.authenticate(world.tokens.create_access_token(str(me.id), ["rider"])[0])


def verified_driver(world, admin, svc, name="Bilal Ahmed", at=(33.6950, 73.0660), online=True):
    me = world.new_rider(name)
    world.profile.apply_for_driver(me)
    ids = [world.verification.submit_cnic(me, f"37405{2000000 + world._n:07d}1", jpeg("front_image"), png("back_image"))["id"],
           world.verification.submit_licence(me, "LHR-12345", FUTURE, jpeg("front_image"))["id"]]
    vehicle = world.verification.register_vehicle(me, f"LEA-{world._n:03d}", "Suzuki", "Cultus", "White", 2019)
    ids.append(world.verification.submit_vehicle_registration(me, vehicle["id"], jpeg("front_image"))["id"])
    for i in ids:
        world.admin_svc.approve(admin, i)
    me = world.auth.authenticate(world.tokens.create_access_token(str(me.id), ["rider", "driver"])[0])
    if online:
        svc[1].set_availability(me, True)
        svc[1].update_location(me, *at)
    return me


def shift_time(monkeypatch, seconds):
    """Move the service clock forward (offers expire lazily on the next poll)."""
    base = utcnow()
    fake = lambda: base + timedelta(seconds=seconds)  # noqa: E731
    for mod in ("app.services.ride_service", "app.services.driver_service"):
        monkeypatch.setattr(f"{mod}.utcnow", fake)


# ------------------------------------------------------------------ booking (FR-BKG-09..13)
def test_booking_creates_requested_ride_and_offers_nearest_driver(world, svc, admin):
    rides, drivers = svc
    far = verified_driver(world, admin, svc, "Far Driver", at=(33.7100, 73.0800))      # ~2.2 km
    near = verified_driver(world, admin, svc, "Near Driver", at=(33.6950, 73.0660))    # ~150 m
    rider = approved_rider(world, admin)
    ride = rides.book(rider, PICKUP, DEST)
    assert ride["status"] == "REQUESTED" and ride["driver"] is None
    assert ride["fare"]["total"] == 533.0 and ride["fare"]["currency"] == "PKR"  # server-side fare (8.2 km, 21 min)
    offer = drivers.current_offer(near)
    assert offer and offer["ride_id"] == ride["id"] and 0 < offer["seconds_remaining"] <= 30
    assert offer["rider_first_name"] == "Ayesha"
    assert "mobile" not in str(offer) and "cnic" not in str(offer).lower()  # AC-DRV-06
    assert drivers.current_offer(far) is None
    hist = world.uow.ride_history.for_ride(world.uow.offers.pending_for_driver(near.id).ride_id)
    assert [h.to_status for h in hist] == ["REQUESTED"]


def test_booking_rules(world, svc, admin):
    rides, _ = svc
    rider = approved_rider(world, admin)
    verified_driver(world, admin, svc)
    rides.book(rider, PICKUP, DEST)
    assert err(rides.book, rider, PICKUP, DEST).code == "ACTIVE_RIDE_EXISTS"  # one active ride
    unapproved = world.new_rider("No Cnic")
    assert err(rides.book, unapproved, PICKUP, DEST).code == "CNIC_NOT_APPROVED"
    far = {"latitude": 31.5, "longitude": 74.3}
    other = approved_rider(world, admin, "Other Rider")
    assert err(rides.book, other, far, DEST).code == "OUTSIDE_SERVICE_AREA"


def test_no_driver_found_when_nobody_is_eligible(world, svc, admin):
    rides, _ = svc
    verified_driver(world, admin, svc, "Too Far", at=(33.75, 73.20))  # > 5 km
    rider = approved_rider(world, admin)
    assert rides.book(rider, PICKUP, DEST)["status"] == "NO_DRIVER_FOUND"
    assert rides.active(rider) is None
    assert rides.book(rider, PICKUP, DEST)["status"] == "NO_DRIVER_FOUND"  # can book again


def test_ineligible_drivers_never_get_offers(world, svc, admin, monkeypatch):  # AC-DRV-01
    rides, drivers = svc
    offline = verified_driver(world, admin, svc, "Offline", online=False)
    stale = verified_driver(world, admin, svc, "Stale")
    p = world.uow.drivers.get_profile(stale.id)
    p.last_location_at = utcnow() - timedelta(seconds=120)
    unverified = world.new_rider("Unverified")
    world.profile.apply_for_driver(unverified)
    rider = approved_rider(world, admin)
    assert rides.book(rider, PICKUP, DEST)["status"] == "NO_DRIVER_FOUND"
    assert drivers.current_offer(offline) is None and drivers.current_offer(stale) is None


def test_own_ride_never_offered_to_self(world, svc, admin):
    rides, drivers = svc
    me = verified_driver(world, admin, svc, "Both Roles")
    assert rides.book(me, PICKUP, DEST)["status"] == "NO_DRIVER_FOUND"


def test_tie_breaks_on_lowest_driver_id(world, svc, admin):
    rides, drivers = svc
    a = verified_driver(world, admin, svc, "Driver A", at=(33.6950, 73.0660))
    b = verified_driver(world, admin, svc, "Driver B", at=(33.6950, 73.0660))
    rider = approved_rider(world, admin)
    rides.book(rider, PICKUP, DEST)
    winner = min((a, b), key=lambda d: str(d.id))
    assert drivers.current_offer(winner) is not None


# ------------------------------------------------------------------ offers (AC-DRV-02..05)
def test_reject_moves_to_next_driver_then_no_driver_found(world, svc, admin):  # AC-DRV-03
    rides, drivers = svc
    d1 = verified_driver(world, admin, svc, "First", at=(33.6950, 73.0660))
    d2 = verified_driver(world, admin, svc, "Second", at=(33.7000, 73.0700))
    rider = approved_rider(world, admin)
    ride = rides.book(rider, PICKUP, DEST)
    drivers.reject(d1, drivers.current_offer(d1)["offer_id"])
    o2 = drivers.current_offer(d2)
    assert o2 and o2["ride_id"] == ride["id"]
    drivers.reject(d2, o2["offer_id"])
    assert rides.get(rider, ride["id"])["status"] == "NO_DRIVER_FOUND"
    assert drivers.current_offer(d1) is None  # never re-offered to someone who declined


def test_expired_offer_moves_on_and_cannot_be_accepted(world, svc, admin, monkeypatch):  # AC-DRV-02
    rides, drivers = svc
    d1 = verified_driver(world, admin, svc, "Slow", at=(33.6950, 73.0660))
    d2 = verified_driver(world, admin, svc, "Second", at=(33.7000, 73.0700))
    rider = approved_rider(world, admin)
    ride = rides.book(rider, PICKUP, DEST)
    offer_id = drivers.current_offer(d1)["offer_id"]
    # keep d2's location fresh at the shifted time
    shift_time(monkeypatch, 31)
    world.uow.drivers.get_profile(d2.id).last_location_at = utcnow() + timedelta(seconds=31)
    assert err(drivers.accept, d1, offer_id).code == "OFFER_EXPIRED"
    assert rides.get(rider, ride["id"])["status"] == "REQUESTED"
    assert drivers.current_offer(d2)["ride_id"] == ride["id"]


def test_max_offers_ends_search(world, svc, admin):
    rides, drivers = svc
    world.uow.settings.values["max_offers_per_ride"] = "2"
    ds = [verified_driver(world, admin, svc, f"Driver {chr(65 + i)}", at=(33.6950 + i * 0.001, 73.0660)) for i in range(3)]
    rider = approved_rider(world, admin)
    ride = rides.book(rider, PICKUP, DEST)
    for d in ds[:2]:
        drivers.reject(d, drivers.current_offer(d)["offer_id"])
    assert rides.get(rider, ride["id"])["status"] == "NO_DRIVER_FOUND"
    assert drivers.current_offer(ds[2]) is None


def test_accept_assigns_driver_and_vehicle(world, svc, admin):  # AC-DRV-04
    rides, drivers = svc
    d = verified_driver(world, admin, svc)
    rider = approved_rider(world, admin)
    ride = rides.book(rider, PICKUP, DEST)
    accepted = drivers.accept(d, drivers.current_offer(d)["offer_id"])
    assert accepted["status"] == "ACCEPTED" and accepted["driver"]["id"] == str(d.id)
    seen = rides.get(rider, ride["id"])
    assert seen["driver"]["vehicle"]["make"] == "Suzuki" and seen["driver"]["location"] is not None
    assert seen["timestamps"]["accepted_at"] is not None
    assert "mobile" not in str(seen["driver"])
    assert err(drivers.set_availability, d, True).code == "ACTIVE_RIDE_EXISTS"


def test_accept_and_cancel_race_exactly_one_wins(world, svc, admin):  # AC-DRV-05
    rides, drivers = svc
    d = verified_driver(world, admin, svc)
    rider = approved_rider(world, admin)
    ride = rides.book(rider, PICKUP, DEST)
    offer_id = drivers.current_offer(d)["offer_id"]
    rides.cancel(rider, ride["id"], "Changed my mind")       # rider wins
    e = err(drivers.accept, d, offer_id)                      # driver loses
    assert e.status_code == 409
    assert rides.get(rider, ride["id"])["status"] == "CANCELLED"
    import uuid
    assert [o.status for o in world.uow.offers.for_ride(uuid.UUID(ride["id"]))] == ["CANCELLED"]


def test_accept_after_accept_is_409_and_offer_of_other_driver_is_404(world, svc, admin):
    rides, drivers = svc
    d1 = verified_driver(world, admin, svc, "One")
    d2 = verified_driver(world, admin, svc, "Two", at=(33.7, 73.07))
    rider = approved_rider(world, admin)
    rides.book(rider, PICKUP, DEST)
    offer_id = drivers.current_offer(d1)["offer_id"]
    assert err(drivers.accept, d2, offer_id).status_code == 404
    drivers.accept(d1, offer_id)
    assert err(drivers.accept, d1, offer_id).status_code == 409


def test_failed_guard_rolls_back_ride_assignment(world, svc, admin, monkeypatch):
    rides, drivers = svc
    d = verified_driver(world, admin, svc)
    rider = approved_rider(world, admin)
    ride = rides.book(rider, PICKUP, DEST)
    offer_id = drivers.current_offer(d)["offer_id"]
    monkeypatch.setattr(world.uow.offers, "try_close", lambda *a, **k: False)
    assert err(drivers.accept, d, offer_id).status_code == 409
    assert world.uow.rides.get(__import__("uuid").UUID(ride["id"])).status == "REQUESTED"


# ------------------------------------------------------------------ availability / location
def test_availability_rules(world, svc, admin):
    rides, drivers = svc
    rider_only = world.new_rider("Just Rider")
    assert err(drivers.set_availability, rider_only, True).status_code == 403
    pending = world.new_rider("Pending Driver")
    world.profile.apply_for_driver(pending)
    pending = world.auth.authenticate(world.tokens.create_access_token(str(pending.id), ["rider", "driver"])[0])
    assert err(drivers.set_availability, pending, True).code == "DRIVER_NOT_VERIFIED"
    assert err(drivers.update_location, pending, 33.7, 73.0).code == "DRIVER_NOT_AVAILABLE"
    d = verified_driver(world, admin, svc, online=False)
    assert drivers.set_availability(d, True) == {"is_available": True}
    assert err(drivers.update_location, d, 123, 73.0).status_code == 422
    drivers.update_location(d, 33.7, 73.05)
    assert drivers.status(d)["last_location_at"] is not None


def test_expired_licence_cannot_go_online(world, svc, admin):
    _, drivers = svc
    d = verified_driver(world, admin, svc, online=False)
    from app.domain.enums import DocumentType
    world.uow.documents.latest(d.id, DocumentType.DRIVING_LICENCE).expiry_date = today_pkt()
    assert err(drivers.set_availability, d, True).code == "LICENCE_EXPIRED"


def test_going_offline_or_logout_passes_offer_on(world, svc, admin):  # FR-DRV-12
    rides, drivers = svc
    d1 = verified_driver(world, admin, svc, "One")
    d2 = verified_driver(world, admin, svc, "Two", at=(33.7, 73.07))
    rider = approved_rider(world, admin)
    ride = rides.book(rider, PICKUP, DEST)
    drivers.set_availability(d1, False)
    assert drivers.current_offer(d2)["ride_id"] == ride["id"]
    world.auth.logout(d2, None)
    assert world.uow.drivers.get_profile(d2.id).is_available is False
    assert rides.get(rider, ride["id"])["status"] == "NO_DRIVER_FOUND"


# ------------------------------------------------------------------ trip states (AC-RST-01)
def _accepted(world, svc, admin):
    rides, drivers = svc
    d = verified_driver(world, admin, svc)
    rider = approved_rider(world, admin)
    ride = rides.book(rider, PICKUP, DEST)
    drivers.accept(d, drivers.current_offer(d)["offer_id"])
    return rides, drivers, d, rider, ride["id"]


def test_full_trip_lifecycle_and_history(world, svc, admin):
    rides, drivers, d, rider, rid = _accepted(world, svc, admin)
    assert rides.driver_step(d, rid, "ARRIVED")["status"] == "ARRIVED"
    assert rides.driver_step(d, rid, "STARTED")["status"] == "STARTED"
    assert err(rides.cancel, rider, rid).code == "INVALID_STATE_TRANSITION"  # no cancel after start
    done = rides.driver_step(d, rid, "COMPLETED")
    assert done["status"] == "COMPLETED" and all(done["timestamps"][k] for k in
                                                 ("requested_at", "accepted_at", "arrived_at", "started_at", "completed_at"))
    timeline = rides.get(rider, rid)["status_history"]
    assert [t["to"] for t in timeline] == ["REQUESTED", "ACCEPTED", "ARRIVED", "STARTED", "COMPLETED"]
    assert rides.active(rider) is None and rides.active(d) is None
    assert drivers.status(d)["is_available"] is True  # driver can take the next ride


def test_invalid_transitions_and_actors(world, svc, admin):  # AC-RST-01
    rides, drivers, d, rider, rid = _accepted(world, svc, admin)
    assert err(rides.driver_step, d, rid, "STARTED").status_code == 409     # skip ARRIVED
    assert err(rides.driver_step, d, rid, "COMPLETED").status_code == 409
    assert err(rides.driver_step, rider, rid, "ARRIVED").status_code == 403  # rider is not a driver
    stranger = verified_driver(world, admin, svc, "Stranger", at=(33.71, 73.08))
    assert err(rides.driver_step, stranger, rid, "ARRIVED").status_code == 403
    assert err(rides.cancel, stranger, rid).status_code == 403
    assert err(rides.get, stranger, rid).status_code == 404
    assert err(rides.get, rider, "not-a-uuid").status_code == 404


def test_driver_cancel_before_start_records_role_and_reason(world, svc, admin):
    rides, drivers, d, rider, rid = _accepted(world, svc, admin)
    rides.driver_step(d, rid, "ARRIVED")
    out = rides.cancel(d, rid, "  Rider   not at pickup ")
    assert out["cancellation"] == {"cancelled_by_role": "driver", "reason": "Rider not at pickup"}
    assert err(rides.cancel, rider, rid).status_code == 409
    assert err(rides.cancel, rider, rid, "x" * 201).status_code in (409, 422)


# ------------------------------------------------------------------ history (FR-HST)
def test_history_per_role_filters_and_counterpart(world, svc, admin):
    rides, drivers, d, rider, rid = _accepted(world, svc, admin)
    for s in ("ARRIVED", "STARTED", "COMPLETED"):
        rides.driver_step(d, rid, s)
    items, meta = rides.history(rider, None, None, None, None)
    assert meta["total"] == 1 and items[0]["counterpart_name"] == "Bilal Ahmed" and items[0]["fare_total"] == 533.0
    items, meta = rides.history(d, "driver", "COMPLETED", today_pkt().isoformat(), today_pkt().isoformat())
    assert meta["total"] == 1 and items[0]["counterpart_name"] == "Ayesha Khan"
    assert rides.history(d, "driver", "CANCELLED", None, None)[1]["total"] == 0
    assert err(rides.history, rider, "driver", None, None, None).status_code == 422
    assert err(rides.history, rider, None, None, "2026-13-01", None).status_code == 422


# ------------------------------------------------------------------ ratings and SOS
def test_ratings_once_per_side_after_completion(world, svc, admin):
    rides, drivers, d, rider, rid = _accepted(world, svc, admin)
    assert err(rides.rate, rider, rid, 5).status_code == 409  # not completed yet
    for s in ("ARRIVED", "STARTED", "COMPLETED"):
        rides.driver_step(d, rid, s)
    assert err(rides.rate, rider, rid, 6).status_code == 422
    rides.rate(rider, rid, 5, "Great ride")
    rides.rate(d, rid, 4)
    assert err(rides.rate, rider, rid, 3).code == "DUPLICATE_RESOURCE"
    assert world.uow.ratings.summary_for(d.id) == (5.0, 1)
    assert rides.get(rider, rid)["my_rating"]["stars"] == 5
    assert drivers.status(d)["rating"] == {"average": 5.0, "count": 1}


def test_sos_only_during_active_ride_and_lists_contacts(world, svc, admin):
    from app.services.account_service import AccountService
    rides, drivers, d, rider, rid = _accepted(world, svc, admin)
    AccountService(world.uow).add_contact(rider, "Sara Khan", "03111234567", "Sister")
    out = rides.sos(rider, rid, 33.69, 73.06)
    assert [n["number"] for n in out["emergency_numbers"]] == ["15", "1122"]
    assert out["emergency_contacts"] == [{"name": "Sara Khan", "mobile_number": "+923111234567"}]
    assert world.uow.sos.count_open() == 1
    for s in ("ARRIVED", "STARTED", "COMPLETED"):
        rides.driver_step(d, rid, s)
    assert err(rides.sos, rider, rid).status_code == 409
