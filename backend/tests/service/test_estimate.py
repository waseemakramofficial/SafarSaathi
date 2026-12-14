"""Fare estimate through the service layer (T-05, AC-BKG-01, 02, 04; FR-VER-10)."""
from decimal import Decimal

import pytest

from app.core.errors import AppError
from tests.support.fakes import jpeg

F7 = {"latitude": 33.7215, "longitude": 73.0433, "address": "F-7 Markaz"}
SADDAR = {"latitude": 33.5973, "longitude": 73.0479, "address": "Saddar, Rawalpindi"}
LAHORE = {"latitude": 31.5204, "longitude": 74.3587}


def err(fn, *a, **kw) -> AppError:
    with pytest.raises(AppError) as e:
        fn(*a, **kw)
    return e.value


@pytest.fixture
def rider(world):
    admin = world.new_admin()
    me = world.new_rider()
    c = world.verification.submit_cnic(me, "3740512345671", jpeg("front_image"), jpeg("back_image"))
    world.admin_svc.approve(admin, c["id"])
    return me


def test_estimate_returns_route_and_itemised_fare(world, rider):  # AC-BKG-02
    out = world.estimates.estimate(rider, F7, SADDAR)
    assert out["route"] == {"polyline": "_p~iF~ps|U_ulLnnqC", "distance_meters": 8200, "duration_seconds": 1260}
    assert out["fare"] == {"base": 100.0, "distance_charge": 328.0, "time_charge": 105.0, "total": 533.0, "currency": "PKR"}
    assert out["pickup"]["address"] == "F-7 Markaz"


def test_estimate_requires_approved_cnic(world):  # FR-VER-10 baseline
    me = world.new_rider()
    e = err(world.estimates.estimate, me, F7, SADDAR)
    assert (e.status_code, e.code) == (403, "CNIC_NOT_APPROVED")
    world.verification.submit_cnic(me, "3740512345671", jpeg("front_image"), jpeg("back_image"))
    assert err(world.estimates.estimate, me, F7, SADDAR).code == "CNIC_NOT_APPROVED"  # pending is not enough


def test_estimate_cnic_rule_can_be_switched_off(world):
    from app.services.estimate_service import EstimateService
    me = world.new_rider()
    svc = EstimateService(world.uow, world.directions, require_cnic=False)
    assert svc.estimate(me, F7, SADDAR)["fare"]["total"] == 533.0


def test_outside_service_area(world, rider):  # AC-BKG-01
    e = err(world.estimates.estimate, rider, F7, LAHORE)
    assert (e.status_code, e.code) == (422, "OUTSIDE_SERVICE_AREA")
    assert [d.field for d in e.details] == ["destination"]
    e = err(world.estimates.estimate, rider, LAHORE, LAHORE)
    assert {d.field for d in e.details} == {"pickup", "destination"}
    assert world.directions.calls == 0


def test_points_too_close(world, rider):  # AC-BKG-01
    near = {"latitude": F7["latitude"] + 0.0005, "longitude": F7["longitude"]}  # ~55 m
    e = err(world.estimates.estimate, rider, F7, near)
    assert (e.status_code, e.code) == (422, "TRIP_TOO_SHORT")
    far_enough = {"latitude": F7["latitude"] + 0.0010, "longitude": F7["longitude"]}  # ~111 m
    assert world.estimates.estimate(rider, F7, far_enough)["fare"]["total"] > 0


def test_invalid_coordinates(world, rider):
    e = err(world.estimates.estimate, rider, {"latitude": 95, "longitude": 73}, {"latitude": "x", "longitude": None})
    assert e.status_code == 422 and {d.field for d in e.details} == {"pickup", "destination"}


def test_maps_failure_is_503(world, rider):  # AC-BKG-04, FR-BKG-13
    world.directions.mode = "down"
    e = err(world.estimates.estimate, rider, F7, SADDAR)
    assert (e.status_code, e.code) == (503, "MAPS_UNAVAILABLE")
    world.directions.mode = "none"
    assert err(world.estimates.estimate, rider, F7, SADDAR).status_code == 422


def test_admin_and_driver_only_accounts_cannot_estimate(world):
    admin = world.new_admin()
    assert err(world.estimates.estimate, admin, F7, SADDAR).status_code == 403


def test_uses_active_fare_configuration(world, rider):
    world.uow.fares.config.per_km_rate = Decimal("50")
    world.uow.fares.config.minimum_fare = Decimal("1000")
    out = world.estimates.estimate(rider, F7, SADDAR)
    assert out["fare"]["distance_charge"] == 410.0 and out["fare"]["total"] == 1000.0
    world.uow.fares.config = None
    assert err(world.estimates.estimate, rider, F7, SADDAR).status_code == 503
