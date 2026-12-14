"""Admin operations (FR-ADM-08..13, AC-BKG-05) and account extras (FR-AUTH-10, FR-PRF-03, contacts, split)."""
import uuid

import pytest

from app.core.errors import AppError
from app.services.account_service import AccountService
from app.services.admin_ops_service import AdminOpsService
from app.services.driver_service import DriverService
from app.services.ride_service import RideService
from tests.service.test_rides import DEST, PICKUP, approved_rider, verified_driver
from tests.support.fakes import jpeg


def err(fn, *a, **kw) -> AppError:
    with pytest.raises(AppError) as e:
        fn(*a, **kw)
    return e.value


@pytest.fixture
def svc(world):
    rides = RideService(world.uow, world.directions, world.storage)
    return rides, DriverService(world.uow, rides)


@pytest.fixture
def ops(world):
    return AdminOpsService(world.uow, world.storage)


@pytest.fixture
def acct(world):
    return AccountService(world.uow, world.hasher, world.storage)


# ------------------------------------------------------------------ users
def test_user_search_detail_and_suspension(world, ops, svc):
    admin = world.new_admin()
    rider = approved_rider(world, admin, "Ayesha Khan")
    d = verified_driver(world, admin, svc, "Bilal Ahmed")
    items, meta = ops.users(admin, "bilal", None, None)
    assert meta["total"] == 1 and items[0]["driver_status"] == "VERIFIED"
    assert ops.users(admin, None, "driver", None)[1]["total"] == 1
    assert err(ops.users, admin, None, "pilot", None).status_code == 422
    detail = ops.user_detail(admin, str(d.id))
    assert detail["driver"]["is_available"] and len(detail["documents"]) == 3
    tokens = world.auth.login(rider.user.mobile_number, "Passw0rdX")
    assert err(ops.set_user_status, admin, str(rider.id), "SUSPENDED", None).status_code == 422  # reason needed
    ops.set_user_status(admin, str(rider.id), "SUSPENDED", "Abusive behaviour")
    assert err(world.auth.refresh, tokens["refresh_token"]).status_code == 401           # signed out
    assert err(world.auth.authenticate, tokens["access_token"]).code == "ACCOUNT_SUSPENDED"
    ops.set_user_status(admin, str(d.id), "SUSPENDED", "Documents fraud")
    assert world.uow.drivers.get_profile(d.id).is_available is False
    assert err(ops.set_user_status, admin, str(admin.id), "SUSPENDED", "Testing self").code == "CANNOT_CHANGE_SELF"
    ops.set_user_status(admin, str(rider.id), "ACTIVE", None)
    actions = [a["action"] for a in ops.audit_logs(admin)[0]]
    assert actions[:3] == ["USER_REACTIVATED", "USER_SUSPENDED", "USER_SUSPENDED"]
    assert err(ops.users, rider, None, None, None).status_code == 403


def test_cannot_suspend_during_active_ride(world, ops, svc):
    admin = world.new_admin()
    rides, _ = svc
    verified_driver(world, admin, svc)
    rider = approved_rider(world, admin)
    rides.book(rider, PICKUP, DEST)
    assert err(ops.set_user_status, admin, str(rider.id), "SUSPENDED", "Testing now").code == "ACTIVE_RIDE_EXISTS"


# ------------------------------------------------------------------ rides
def test_admin_ride_list_and_detail_with_offers(world, ops, svc):
    admin = world.new_admin()
    rides, drivers = svc
    d = verified_driver(world, admin, svc)
    rider = approved_rider(world, admin)
    ride = rides.book(rider, PICKUP, DEST)
    drivers.reject(d, drivers.current_offer(d)["offer_id"])
    items, meta = ops.rides(admin, "NO_DRIVER_FOUND", None, None)
    assert meta["total"] == 1 and items[0]["rider_name"] == "Ayesha Khan"
    detail = ops.ride_detail(admin, ride["id"])
    assert [o["status"] for o in detail["offers"]] == ["REJECTED"]
    assert [h["to"] for h in detail["status_history"]] == ["REQUESTED", "NO_DRIVER_FOUND"]
    assert err(ops.rides, admin, "FLYING", None, None).status_code == 422
    assert err(ops.ride_detail, admin, str(uuid.uuid4())).status_code == 404


# ------------------------------------------------------------------ fares (AC-BKG-05) and settings
def test_fare_change_applies_to_new_bookings_only(world, ops, svc):
    admin = world.new_admin()
    rides, _ = svc
    rider = approved_rider(world, admin)
    first = rides.book(rider, PICKUP, DEST)
    assert first["fare"]["total"] == 533.0
    new = ops.set_fare_config(admin, 150, 50, 5)
    assert new["is_active"] and ops.fare_config(admin)["active"]["base_fare"] == 150.0
    assert len(ops.fare_config(admin)["history"]) == 2
    assert rides.get(rider, first["id"])["fare"]["total"] == 533.0               # stored fare unchanged
    other = approved_rider(world, admin, "Other Rider")
    assert rides.book(other, PICKUP, DEST)["fare"]["total"] == 665.0              # 150 + 410 + 105
    assert err(ops.set_fare_config, admin, -1, 50, 5).status_code == 422
    assert err(ops.set_fare_config, admin, "abc", 50, 5).status_code == 422
    assert "FARE_CONFIG_CHANGED" in [a["action"] for a in ops.audit_logs(admin)[0]]


def test_settings_are_allowlisted_and_validated(world, ops):
    admin = world.new_admin()
    out = ops.set_settings(admin, {"offer_timeout_seconds": 45})
    assert {s["key"]: s["value"] for s in out["editable"]}["offer_timeout_seconds"] == 45
    assert err(ops.set_settings, admin, {"service_area": 1}).status_code == 422
    assert err(ops.set_settings, admin, {"offer_timeout_seconds": 5}).status_code == 422
    assert err(ops.set_settings, admin, {}).status_code == 422


# ------------------------------------------------------------------ analytics and SOS
def test_analytics_and_sos_resolution(world, ops, svc):
    admin = world.new_admin()
    rides, drivers = svc
    d = verified_driver(world, admin, svc)
    rider = approved_rider(world, admin)
    rid = rides.book(rider, PICKUP, DEST)["id"]
    drivers.accept(d, drivers.current_offer(d)["offer_id"])
    sos = rides.sos(rider, rid)
    for s in ("ARRIVED", "STARTED", "COMPLETED"):
        rides.driver_step(d, rid, s)
    a = ops.analytics(admin)
    assert a["total_rides"] == 1 and a["completion_rate"] == 100.0 and a["average_fare"] == 533.0
    assert len(a["rides_per_day"]) == 14 and a["rides_per_day"][-1]["completed"] == 1
    assert a["open_sos"] == 1 and a["drivers_online"] == 1
    items, _ = ops.sos_list(admin, "OPEN")
    assert items[0]["raised_by_role"] == "rider" and items[0]["user_name"] == "Ayesha Khan"
    assert err(ops.resolve_sos, admin, sos["id"], "").status_code == 422
    ops.resolve_sos(admin, sos["id"], "Called rider, all fine")
    assert err(ops.resolve_sos, admin, sos["id"], "Again please").status_code == 409
    assert ops.analytics(admin)["open_sos"] == 0


# ------------------------------------------------------------------ account
def test_change_password(world, acct):
    me = world.new_rider()
    other_device = world.auth.login(me.user.mobile_number, "Passw0rdX")
    assert err(acct.change_password, me, "wrong", "NewPassw0rd").status_code == 401
    assert err(acct.change_password, me, "Passw0rdX", "short").status_code == 422
    acct.change_password(me, "Passw0rdX", "NewPassw0rd")
    assert err(world.auth.refresh, other_device["refresh_token"]).status_code == 401
    assert world.login_as(me.user.mobile_number, "NewPassw0rd")
    assert err(world.auth.login, me.user.mobile_number, "Passw0rdX").status_code == 401


def test_profile_photo(world, acct):
    me = world.new_rider()
    out = acct.set_photo(me, jpeg("photo"))
    assert out["photo_url"].startswith("https://signed.example/")
    from app.services.profile_service import ProfileService
    assert ProfileService(world.uow, world.storage).get_me(me)["photo_url"] == out["photo_url"]
    assert err(acct.set_photo, me, jpeg("photo", size=2 * 1024 * 1024 + 1)).status_code == 413
    assert err(acct.set_photo, me, None).status_code == 422


def test_emergency_contacts(world, acct):
    me = world.new_rider()
    c = acct.add_contact(me, "Sara Khan", "0311-1234567", "Sister")
    assert c["mobile_number"] == "+923111234567"
    assert err(acct.add_contact, me, "Sara Again", "03111234567").code == "DUPLICATE_RESOURCE"
    assert err(acct.add_contact, me, "Self Number", me.user.mobile_number).status_code == 422
    acct.add_contact(me, "Ali Khan", "03121234567")
    acct.add_contact(me, "Omar Khan", "03131234567")
    assert err(acct.add_contact, me, "Fourth One", "03141234567").code == "LIMIT_REACHED"
    other = world.new_rider("Other User")
    assert err(acct.delete_contact, other, c["id"]).status_code == 404
    acct.delete_contact(me, c["id"])
    assert len(acct.contacts(me)) == 2


def test_fare_split_preview(world, acct):
    me = world.new_rider()
    out = acct.split_preview(me, 10000, 1200, [
        {"label": "Ali", "pickup_at_m": 0, "dropoff_at_m": 10000},
        {"label": "Sara", "pickup_at_m": 2000, "dropoff_at_m": 8000}])
    ali, sara = out["passengers"]
    assert ali["shared_fare"] < ali["individual_fare"] and sara["shared_fare"] < sara["individual_fare"]
    assert sara["shared_fare"] < ali["shared_fare"]
    assert err(acct.split_preview, me, 10000, 1200, [{"pickup_at_m": 0, "dropoff_at_m": 100}]).status_code == 422
    assert err(acct.split_preview, me, 10000, 1200, [
        {"label": "A", "pickup_at_m": 5000, "dropoff_at_m": 1000},
        {"label": "B", "pickup_at_m": 0, "dropoff_at_m": 1000}]).status_code == 422
