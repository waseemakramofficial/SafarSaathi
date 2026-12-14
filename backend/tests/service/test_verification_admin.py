"""WF-02 and WF-05 (verification part) through the service layer
(T-03, T-04, T-12 partial; AC-VER-01..06, AC-ADM-01, 02, 04)."""
from datetime import timedelta

import pytest

from app.core.clock import today_pkt, utcnow
from app.core.errors import AppError
from tests.support.fakes import jpeg, png

FUTURE = (today_pkt() + timedelta(days=365)).isoformat()


def err(fn, *a, **kw) -> AppError:
    with pytest.raises(AppError) as e:
        fn(*a, **kw)
    return e.value


def submit_all(world, me, cnic="37405-1234567-1", reg="ABC-123"):
    """Become a driver and submit the three documents. Returns document ids by type."""
    world.profile.apply_for_driver(me)
    c = world.verification.submit_cnic(me, cnic, jpeg("front_image"), png("back_image"))
    lic = world.verification.submit_licence(me, "LHR-12345", FUTURE, jpeg("front_image"))
    vehicle = world.verification.register_vehicle(me, reg, "Suzuki", "Cultus", "White", 2019)
    r = world.verification.submit_vehicle_registration(me, vehicle["id"], jpeg("front_image"))
    return {"CNIC": c["id"], "DRIVING_LICENCE": lic["id"], "VEHICLE_REGISTRATION": r["id"], "vehicle": vehicle}


# ------------------------------------------------------------------ CNIC (AC-VER-01, 06)
def test_cnic_submission_pending_and_stored_privately(world):
    me = world.new_rider()
    out = world.verification.submit_cnic(me, "37405-1234567-1", jpeg("front_image"), png("back_image"))
    assert out["document_type"] == "CNIC" and out["status"] == "PENDING"
    doc = world.uow.documents.latest(me.id, "CNIC")
    assert doc.document_number == "3740512345671"
    assert doc.front_file_path.startswith(f"{me.id}/cnic/") and doc.back_file_path.endswith(".png")
    assert world.profile.get_me(me)["cnic_status"] == "PENDING"


def test_cnic_invalid_number_or_file_creates_nothing(world):
    me = world.new_rider()
    e = err(world.verification.submit_cnic, me, "374051234567", jpeg("front_image"), jpeg("back_image"))
    assert e.status_code == 422 and e.details[0].field == "cnic_number"
    e = err(world.verification.submit_cnic, me, "3740512345671", jpeg("front_image", size=5 * 1024 * 1024 + 1), jpeg("back_image"))
    assert e.status_code == 413
    e = err(world.verification.submit_cnic, me, "3740512345671", jpeg("front_image"), None)
    assert e.status_code == 422 and e.details[0].field == "back_image"
    from app.domain.files import Upload
    e = err(world.verification.submit_cnic, me, "3740512345671", jpeg("front_image"), Upload("back_image", b"%PDF-1.4", "x.png"))
    assert e.status_code == 415
    assert world.uow.documents.rows == {} and world.storage.files == {}


def test_duplicate_cnic_across_accounts_409(world):  # AC-VER-06
    a = world.new_rider("Ayesha Khan")
    b = world.new_rider("Bilal Ahmed")
    world.verification.submit_cnic(a, "3740512345671", jpeg("front_image"), jpeg("back_image"))
    e = err(world.verification.submit_cnic, b, "37405-1234567-1", jpeg("front_image"), jpeg("back_image"))
    assert (e.status_code, e.code) == (409, "DUPLICATE_RESOURCE")


def test_cannot_resubmit_while_pending_or_approved(world):
    admin = world.new_admin()
    me = world.new_rider()
    c = world.verification.submit_cnic(me, "3740512345671", jpeg("front_image"), jpeg("back_image"))
    assert err(world.verification.submit_cnic, me, "3740512345671", jpeg("front_image"), jpeg("back_image")).status_code == 409
    world.admin_svc.approve(admin, c["id"])
    assert err(world.verification.submit_cnic, me, "3740512345671", jpeg("front_image"), jpeg("back_image")).status_code == 409


def test_storage_failure_is_503_and_nothing_saved(world):
    me = world.new_rider()
    world.storage.fail = True
    e = err(world.verification.submit_cnic, me, "3740512345671", jpeg("front_image"), jpeg("back_image"))
    assert (e.status_code, e.code) == (503, "STORAGE_UNAVAILABLE")
    assert world.uow.documents.rows == {}


# ------------------------------------------------------------------ driver-only documents
def test_rider_cannot_submit_driver_documents(world):  # authorization matrix §18.2
    me = world.new_rider()
    assert err(world.verification.submit_licence, me, "L1", FUTURE, jpeg("front_image")).status_code == 403
    assert err(world.verification.register_vehicle, me, "ABC-1", "Suzuki", "Alto", "Red", 2020).status_code == 403


def test_expired_licence_rejected(world):  # AC-VER-02
    me = world.new_rider()
    world.profile.apply_for_driver(me)
    yesterday = (today_pkt() - timedelta(days=1)).isoformat()
    e = err(world.verification.submit_licence, me, "L1", yesterday, jpeg("front_image"))
    assert e.status_code == 422 and e.details[0].field == "expiry_date"
    e = err(world.verification.submit_licence, me, "L1", today_pkt().isoformat(), jpeg("front_image"))
    assert e.status_code == 422


def test_vehicle_rules(world):
    me = world.new_rider("Ayesha Khan")
    other = world.new_rider("Bilal Ahmed")
    world.profile.apply_for_driver(me)
    world.profile.apply_for_driver(other)
    v = world.verification.register_vehicle(me, " abc-123 ", "Suzuki", "Cultus", "White", 2019)
    assert v["registration_number"] == "ABC-123" and v["is_active"]
    assert err(world.verification.register_vehicle, me, "XYZ-9", "Toyota", "Corolla", "Black", 2018).status_code == 409
    assert err(world.verification.register_vehicle, other, "ABC-123", "Toyota", "Corolla", "Black", 2018).status_code == 409
    e = err(world.verification.register_vehicle, other, "", "", "Corolla", "Black", 1980)
    assert {d.field for d in e.details} == {"registration_number", "make", "manufacture_year"}
    # registration document only for your own active vehicle
    assert err(world.verification.submit_vehicle_registration, other, v["id"], jpeg("front_image")).status_code == 404
    assert err(world.verification.submit_vehicle_registration, me, "not-a-uuid", jpeg("front_image")).status_code == 422


# ------------------------------------------------------------------ full WF-02 (AC-VER-04, 05)
def test_full_verification_workflow(world):
    admin = world.new_admin()
    me = world.new_rider()
    ids = submit_all(world, me)
    assert world.uow.drivers.get_profile(me.id).status == "PENDING"
    status = world.verification.status(me)
    assert status["driver_status"] == "PENDING"
    assert [d["document_type"] for d in status["documents"]] == ["CNIC", "DRIVING_LICENCE", "VEHICLE_REGISTRATION"]
    assert all("document_number" not in d for d in status["documents"])  # NFR-PRV-01

    # queue shows all three, oldest first
    items, meta = world.admin_svc.queue(admin)
    assert [i["id"] for i in items] == [ids["CNIC"], ids["DRIVING_LICENCE"], ids["VEHICLE_REGISTRATION"]]
    assert meta == {"page": 1, "page_size": 20, "total": 3} and items[0]["user_name"] == "Ayesha Khan"
    only_licence, _ = world.admin_svc.queue(admin, document_type="DRIVING_LICENCE")
    assert [i["id"] for i in only_licence] == [ids["DRIVING_LICENCE"]]

    # CNIC + licence approved, registration pending -> PENDING (AC-VER-05)
    assert world.admin_svc.approve(admin, ids["CNIC"])["driver_status"] == "PENDING"
    assert world.admin_svc.approve(admin, ids["DRIVING_LICENCE"])["driver_status"] == "PENDING"
    # reject registration -> REJECTED with reason visible to the user (AC-VER-04)
    out = world.admin_svc.reject(admin, ids["VEHICLE_REGISTRATION"], "Image is blurred; please resubmit")
    assert out["status"] == "REJECTED" and out["driver_status"] == "REJECTED"
    reg = [d for d in world.verification.status(me)["documents"] if d["document_type"] == "VEHICLE_REGISTRATION"][0]
    assert reg["status"] == "REJECTED" and reg["rejection_reason"] == "Image is blurred; please resubmit"

    # resubmission: new PENDING record, old one kept
    new = world.verification.submit_vehicle_registration(me, ids["vehicle"]["id"], jpeg("front_image"))
    assert new["status"] == "PENDING" and new["id"] != ids["VEHICLE_REGISTRATION"]
    old = world.uow.documents.get(__import__("uuid").UUID(ids["VEHICLE_REGISTRATION"]))
    assert old.is_latest is False and old.status == "REJECTED"
    assert world.uow.drivers.get_profile(me.id).status == "PENDING"

    # approve -> VERIFIED immediately (AC-VER-05)
    assert world.admin_svc.approve(admin, new["id"])["driver_status"] == "VERIFIED"
    assert world.profile.get_me(me)["driver"]["status"] == "VERIFIED"

    # every decision audited (AC-ADM-04 for approve/reject)
    actions = [a.action for a in world.uow.audit.rows]
    assert actions == ["DOCUMENT_APPROVED", "DOCUMENT_APPROVED", "DOCUMENT_REJECTED", "DOCUMENT_APPROVED"]
    assert all(a.admin_id == admin.id and a.created_at for a in world.uow.audit.rows)

    # queue now empty
    assert world.admin_svc.queue(admin)[1]["total"] == 0


def test_rider_only_cnic_approval_has_no_driver_status(world):
    admin = world.new_admin()
    me = world.new_rider()
    c = world.verification.submit_cnic(me, "3740512345671", jpeg("front_image"), jpeg("back_image"))
    assert world.admin_svc.approve(admin, c["id"]) == {"id": c["id"], "status": "APPROVED",
                                                       "rejection_reason": None, "driver_status": None}


# ------------------------------------------------------------------ admin rules (AC-ADM-02)
def test_admin_decision_rules(world):
    admin = world.new_admin()
    me = world.new_rider()
    c = world.verification.submit_cnic(me, "3740512345671", jpeg("front_image"), jpeg("back_image"))
    e = err(world.admin_svc.reject, admin, c["id"], "short")
    assert e.status_code == 422 and e.details[0].field == "reason"
    world.admin_svc.approve(admin, c["id"])
    assert err(world.admin_svc.approve, admin, c["id"]).status_code == 409
    assert err(world.admin_svc.reject, admin, c["id"], "Image is blurred").status_code == 409
    assert err(world.admin_svc.approve, admin, "00000000-0000-0000-0000-000000000000").status_code == 404
    assert err(world.admin_svc.approve, admin, "garbage").status_code == 404


def test_admin_endpoints_refuse_non_admins(world):  # AC-AUTH-03 (403 part)
    me = world.new_rider()
    for fn, args in [(world.admin_svc.summary, ()), (world.admin_svc.queue, ()),
                     (world.admin_svc.detail, ("x",)), (world.admin_svc.approve, ("x",)),
                     (world.admin_svc.reject, ("x", "long enough reason"))]:
        assert err(fn, me, *args).status_code == 403


def test_admin_detail_shows_full_cnic_and_signed_urls(world):
    admin = world.new_admin()
    me = world.new_rider()
    c = world.verification.submit_cnic(me, "3740512345671", jpeg("front_image"), jpeg("back_image"))
    d = world.admin_svc.detail(admin, c["id"])
    assert d["document_number"] == "3740512345671"
    assert d["file_urls"]["front"].startswith("https://signed.example/") and d["file_urls"]["back"]
    assert d["user"]["full_name"] == "Ayesha Khan" and d["user"]["cnic_status"] == "PENDING"


def test_queue_pagination_and_validation(world):
    admin = world.new_admin()
    for i in range(25):
        u = world.new_rider(f"Rider {chr(65 + i)}")
        world.verification.submit_cnic(u, f"37405{1000000 + i:07d}1", jpeg("front_image"), jpeg("back_image"))
    page1, meta = world.admin_svc.queue(admin, page=1, page_size=20)
    page2, _ = world.admin_svc.queue(admin, page=2, page_size=20)
    assert len(page1) == 20 and len(page2) == 5 and meta["total"] == 25
    assert page1[0]["submitted_at"] <= page1[-1]["submitted_at"] <= page2[0]["submitted_at"]
    assert err(world.admin_svc.queue, admin, page_size=51).status_code == 422
    assert err(world.admin_svc.queue, admin, document_type="PASSPORT").status_code == 422


# ------------------------------------------------------------------ dashboard (AC-ADM-01)
def test_dashboard_counters_match_data(world):
    admin = world.new_admin()
    a = world.new_rider("Ayesha Khan")
    b = world.new_rider("Bilal Ahmed")
    ids = submit_all(world, b, cnic="3740511111111", reg="LEB-1")
    world.verification.submit_cnic(a, "3740522222222", jpeg("front_image"), jpeg("back_image"))
    for doc_id in (ids["CNIC"], ids["DRIVING_LICENCE"], ids["VEHICLE_REGISTRATION"]):
        world.admin_svc.approve(admin, doc_id)
    now = utcnow()
    from decimal import Decimal
    from app.domain.entities import Ride
    for status, at in (("COMPLETED", now), ("CANCELLED", now), ("COMPLETED", now - timedelta(days=2))):
        r = Ride(rider_id=a.id, fare_config_id=1, pickup_latitude=33.7, pickup_longitude=73.0,
                 destination_latitude=33.6, destination_longitude=73.1, route_polyline="x", distance_meters=1000,
                 duration_seconds=100, fare_base=Decimal(100), fare_distance_charge=Decimal(0),
                 fare_time_charge=Decimal(0), fare_total=Decimal(100), status="REQUESTED", requested_at=at)
        world.uow.rides.rows[r.id] = r
        r.status = status
    s = world.admin_svc.summary(admin)
    assert s["total_users"] == 3 and s["total_riders"] == 2 and s["total_drivers"] == 1
    assert s["verified_drivers"] == 1 and s["pending_documents"] == 1
    assert s["rides_today"] == 2
    assert s["rides_by_status"]["COMPLETED"] == 2 and s["rides_by_status"]["REQUESTED"] == 0
    assert set(s["rides_by_status"]) == {"REQUESTED", "ACCEPTED", "ARRIVED", "STARTED", "COMPLETED", "CANCELLED", "NO_DRIVER_FOUND"}
