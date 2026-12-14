"""Unit tests for pure business rules."""
from datetime import date, datetime, timezone
from decimal import Decimal
from itertools import product

import pytest

from app.core.clock import iso, start_of_today_pkt_utc, today_pkt
from app.core.errors import AppError
from app.domain import polyline
from app.domain import validators as v
from app.domain.driver_status import derive_driver_status
from app.domain.fare import FareRates, calculate_fare
from app.domain.files import Upload, check_image, sniff_image
from app.domain.geo import ServiceArea, haversine_m, valid_coordinate


# ------------------------------------------------------------------ validators (§19.1)
@pytest.mark.parametrize("raw,expected", [
    ("03001234567", "+923001234567"),
    ("+923001234567", "+923001234567"),
    ("923001234567", "+923001234567"),
    ("0300-1234567", "+923001234567"),
    ("0300 123 4567", "+923001234567"),
    ("0300123456", None),          # 10 digits
    ("04001234567", None),         # landline prefix
    ("+924001234567", None),
    ("", None), (None, None), ("abc", None),
])
def test_normalise_mobile(raw, expected):
    assert v.normalise_mobile(raw) == expected


@pytest.mark.parametrize("pw,ok", [
    ("Passw0rdX", True), ("abc123", False), ("abcdefgh", False), ("12345678", False),
    ("a1" * 64, True), ("a1" * 64 + "x", False),
])
def test_password_policy(pw, ok):  # FR-AUTH-03, AC-AUTH-02
    errors = []
    assert (v.check_password(pw, errors) is not None) == ok
    assert (errors == []) == ok
    if not ok:
        assert errors[0].field == "password"


@pytest.mark.parametrize("name,ok", [
    ("Ayesha Khan", True), ("O'Neil-Smith Jr.", True), ("عائشہ خان", True), ("A", False),
    ("x" * 101, False), ("Robert'); DROP TABLE users;--", False), ("Ali 2", False), (" .Ali", False),
])
def test_full_name(name, ok):
    assert (v.check_full_name(name, []) is not None) == ok


def test_email_optional_and_lowercased():
    errors = []
    assert v.check_email(None, errors) is None and errors == []
    assert v.check_email("  ", errors) is None and errors == []
    assert v.check_email("Ayesha@Example.COM", errors) == "ayesha@example.com"
    v.check_email("not-an-email", errors)
    assert errors and errors[0].field == "email"


@pytest.mark.parametrize("raw,expected", [
    ("37405-1234567-1", "3740512345671"), ("3740512345671", "3740512345671"),
    ("374051234567", None), ("37405123456712", None), ("3740A12345671", None), (None, None),
])
def test_cnic(raw, expected):  # FR-VER-01, AC-VER-01
    assert v.normalise_cnic(raw) == expected


def test_mask_cnic():  # NFR-PRV-01
    assert v.mask_cnic("3740512345671") == "*********5671"


def test_licence_expiry_must_be_after_today():  # FR-VER-08, AC-VER-02
    today = date(2026, 12, 14)
    errors = []
    assert v.check_expiry_date("2026-12-13", today, errors) is None
    assert v.check_expiry_date("2026-12-14", today, errors) is None
    assert v.check_expiry_date("14/12/2027", today, errors) is None
    assert len(errors) == 3
    assert v.check_expiry_date("2026-12-15", today, []) == date(2026, 12, 15)


def test_registration_and_year():
    errors = []
    assert v.check_registration_number(" abc-123 ", errors) == "ABC-123"
    assert v.check_registration_number("", errors) is None
    assert v.check_registration_number("X" * 21, errors) is None
    assert v.check_manufacture_year(1990, 2026, errors) == 1990
    assert v.check_manufacture_year(2027, 2026, errors) == 2027
    assert v.check_manufacture_year(2028, 2026, errors) is None
    assert v.check_manufacture_year(1989, 2026, errors) is None
    assert v.check_manufacture_year(True, 2026, errors) is None
    assert v.check_manufacture_year("2019", 2026, errors) is None
    assert len(errors) == 6


def test_rejection_reason_length():  # FR-ADM-05, AC-ADM-02
    assert v.check_rejection_reason("short", []) is None
    assert v.check_rejection_reason("Image is blurred", []) == "Image is blurred"
    assert v.check_rejection_reason("x" * 501, []) is None


# ------------------------------------------------------------------ fare (T-06, AC-BKG-02)
RATES = FareRates(Decimal("100"), Decimal("40"), Decimal("5"))

FARE_TABLE = [
    # distance_m, duration_s, base, distance_charge, time_charge, total  (hand computed)
    (8200, 1260, "100.00", "328.00", "105.00", "533"),   # SDD §9.5 example
    (1000, 60, "100.00", "40.00", "5.00", "145"),
    (100, 30, "100.00", "4.00", "2.50", "107"),          # 106.50 -> 107
    (2345, 333, "100.00", "93.80", "27.75", "222"),      # 221.55 -> 222
    (15000, 1800, "100.00", "600.00", "150.00", "850"),
    (12345, 1111, "100.00", "493.80", "92.58", "687"),   # 92.583.. -> 92.58; 686.38 -> 687
    (1, 1, "100.00", "0.04", "0.08", "101"),             # 100.12 -> 101
    (5555, 777, "100.00", "222.20", "64.75", "387"),     # 386.95 -> 387
    (30000, 3600, "100.00", "1200.00", "300.00", "1600"),
    (999, 59, "100.00", "39.96", "4.92", "145"),         # 144.88 -> 145
    (7001, 901, "100.00", "280.04", "75.08", "456"),     # 455.12 -> 456
]


@pytest.mark.parametrize("dist,dur,base,dc,tc,total", FARE_TABLE)
def test_fare_table(dist, dur, base, dc, tc, total):
    fare = calculate_fare(dist, dur, RATES)
    assert fare.base == Decimal(base)
    assert fare.distance_charge == Decimal(dc)
    assert fare.time_charge == Decimal(tc)
    assert fare.total == Decimal(total)
    # total is always the ceiling of the itemised parts (AC-BKG-02)
    assert fare.total >= fare.base + fare.distance_charge + fare.time_charge
    assert fare.total - (fare.base + fare.distance_charge + fare.time_charge) < 1
    assert fare.as_dict()["currency"] == "PKR"


def test_fare_minimum_applies():
    rates = FareRates(Decimal("100"), Decimal("40"), Decimal("5"), minimum_fare=Decimal("250"))
    fare = calculate_fare(1000, 60, rates)
    assert fare.total == Decimal("250") and fare.minimum_applied
    assert calculate_fare(8200, 1260, rates).total == Decimal("533")


def test_fare_rejects_non_positive():
    with pytest.raises(ValueError):
        calculate_fare(0, 60, RATES)


# ------------------------------------------------------------------ driver status (T-04, AC-VER-05)
def _expected(c, l, r):
    states = (c, l, r)
    if "REJECTED" in states:
        return "REJECTED"
    if None in states:
        return "NOT_SUBMITTED"
    if all(s == "APPROVED" for s in states):
        return "VERIFIED"
    return "PENDING"


@pytest.mark.parametrize("c,l,r", list(product([None, "PENDING", "APPROVED", "REJECTED"], repeat=3)))
def test_driver_status_all_64_combinations(c, l, r):
    assert derive_driver_status(c, l, r) == _expected(c, l, r)


def test_driver_status_examples():
    assert derive_driver_status("APPROVED", "APPROVED", "PENDING") == "PENDING"   # AC-VER-05
    assert derive_driver_status("APPROVED", "APPROVED", "APPROVED") == "VERIFIED"
    assert derive_driver_status("APPROVED", None, None) == "NOT_SUBMITTED"
    assert derive_driver_status("REJECTED", None, None) == "REJECTED"


# ------------------------------------------------------------------ geo
def test_haversine_known_distance():
    # Faisal Mosque -> Rawalpindi Saddar is roughly 13-14 km in a straight line
    d = haversine_m(33.7295, 73.0372, 33.5973, 73.0479)
    assert 14_000 < d < 15_000
    assert haversine_m(33.7, 73.0, 33.7, 73.0) == 0


def test_service_area():
    area = ServiceArea.from_json(None)
    assert area.contains(33.6844, 73.0479)       # Islamabad
    assert area.contains(33.5651, 73.0169)       # Rawalpindi
    assert not area.contains(31.5204, 74.3587)   # Lahore
    assert not area.contains(34.0151, 71.5249)   # Peshawar


@pytest.mark.parametrize("lat,lng,ok", [
    (33.6, 73.0, True), (91, 0, False), (0, 181, False), (float("nan"), 0, False),
    (None, 0, False), ("33.6", 73.0, False), (True, 73.0, False),
])
def test_valid_coordinate(lat, lng, ok):
    assert valid_coordinate(lat, lng) == ok


# ------------------------------------------------------------------ polyline
def test_polyline_google_reference_example():
    points = [(38.5, -120.2), (40.7, -120.95), (43.252, -126.453)]
    assert polyline.encode(points) == "_p~iF~ps|U_ulLnnqC_mqNvxq`@"
    assert polyline.decode("_p~iF~ps|U_ulLnnqC_mqNvxq`@") == points


def test_polyline_roundtrip_twin_cities():
    pts = [(33.69380, 73.06520), (33.60070, 73.06790)]
    assert polyline.decode(polyline.encode(pts)) == pts


# ------------------------------------------------------------------ files (FR-VER-04)
def test_image_sniffing_ignores_extension():
    assert sniff_image(b"\xff\xd8\xff\xe0rest") == ("jpg", "image/jpeg")
    assert sniff_image(b"\x89PNG\r\n\x1a\nrest") == ("png", "image/png")
    assert sniff_image(b"%PDF-1.7") is None
    assert sniff_image(b"") is None


def test_check_image_size_then_type():
    limit = 5 * 1024 * 1024
    big = Upload("front_image", b"\xff\xd8\xff" + b"0" * limit, "a.jpg")
    with pytest.raises(AppError) as e:
        check_image(big, limit)
    assert e.value.status_code == 413
    with pytest.raises(AppError) as e:
        check_image(Upload("front_image", b"GIF89a....", "a.jpg"), limit)
    assert e.value.status_code == 415 and e.value.details[0].field == "front_image"
    exact = Upload("front_image", b"\xff\xd8\xff" + b"0" * (limit - 3), "a.jpg")
    assert check_image(exact, limit).extension == "jpg"


# ------------------------------------------------------------------ clock
def test_pakistan_day_boundaries():
    late_utc = datetime(2026, 12, 14, 20, 0, tzinfo=timezone.utc)  # 01:00 on 15 Dec in PKT
    assert today_pkt(late_utc) == date(2026, 12, 15)
    assert start_of_today_pkt_utc(late_utc) == datetime(2026, 12, 14, 19, 0, tzinfo=timezone.utc)
    assert iso(datetime(2026, 1, 1, tzinfo=timezone.utc)) == "2026-01-01T00:00:00Z"
