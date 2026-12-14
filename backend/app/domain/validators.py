"""Server-side validation rules (SDD §19.1). Pure functions: each returns a cleaned value or
None/raises nothing; callers collect FieldErrors so every failing field is reported at once."""
from __future__ import annotations

import re
from datetime import date

from app.core.errors import FieldError

_MOBILE_LOCAL = re.compile(r"^03\d{9}$")
_MOBILE_INTL = re.compile(r"^\+923\d{9}$")
_MOBILE_INTL_NO_PLUS = re.compile(r"^923\d{9}$")
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
_NAME_EXTRA_CHARS = set(" .-'")

MIN_YEAR = 1990


def normalise_mobile(value: str | None) -> str | None:
    """03XXXXXXXXX / +923XXXXXXXXX (spaces and dashes allowed) -> +923XXXXXXXXX, else None."""
    if not value:
        return None
    s = re.sub(r"[\s-]", "", value)
    if _MOBILE_LOCAL.match(s):
        return "+92" + s[1:]
    if _MOBILE_INTL.match(s):
        return s
    if _MOBILE_INTL_NO_PLUS.match(s):
        return "+" + s
    return None


def check_full_name(value: str | None, errors: list[FieldError], field: str = "full_name") -> str | None:
    name = " ".join((value or "").split())
    if not 2 <= len(name) <= 100:
        errors.append(FieldError(field, "Name must be 2 to 100 characters"))
        return None
    if not all(ch.isalpha() or ch in _NAME_EXTRA_CHARS for ch in name) or not name[0].isalpha():
        errors.append(FieldError(field, "Name may contain only letters, spaces, dots, hyphens and apostrophes"))
        return None
    return name


def check_mobile(value: str | None, errors: list[FieldError], field: str = "mobile_number") -> str | None:
    mobile = normalise_mobile(value)
    if mobile is None:
        errors.append(FieldError(field, "Enter a Pakistani mobile number like 03001234567"))
    return mobile


def check_password(value: str | None, errors: list[FieldError], field: str = "password") -> str | None:
    pw = value or ""
    if not 8 <= len(pw) <= 128:
        errors.append(FieldError(field, "Password must be 8 to 128 characters"))
        return None
    if not any(c.isalpha() for c in pw) or not any(c.isdigit() for c in pw):
        errors.append(FieldError(field, "Password must contain at least one letter and one digit"))
        return None
    return pw


def check_email(value: str | None, errors: list[FieldError], field: str = "email") -> str | None:
    """Optional email: returns lower-cased email, None when empty."""
    if value is None or value.strip() == "":
        return None
    email = value.strip().lower()
    if len(email) > 255 or not _EMAIL.match(email):
        errors.append(FieldError(field, "Enter a valid email address"))
        return None
    return email


def normalise_cnic(value: str | None) -> str | None:
    if not value:
        return None
    digits = re.sub(r"[\s-]", "", value)
    return digits if re.fullmatch(r"\d{13}", digits) else None


def check_cnic(value: str | None, errors: list[FieldError], field: str = "cnic_number") -> str | None:
    cnic = normalise_cnic(value)
    if cnic is None:
        errors.append(FieldError(field, "CNIC must be exactly 13 digits"))
    return cnic


def mask_cnic(cnic: str | None) -> str | None:
    """NFR-PRV-01: last 4 digits visible."""
    if not cnic:
        return None
    return "*" * (len(cnic) - 4) + cnic[-4:]


def check_licence_number(value: str | None, errors: list[FieldError], field: str = "licence_number") -> str | None:
    s = (value or "").strip()
    if not 1 <= len(s) <= 30:
        errors.append(FieldError(field, "Licence number is required (max 30 characters)"))
        return None
    return s.upper()


def check_expiry_date(value: str | date | None, today: date, errors: list[FieldError],
                      field: str = "expiry_date") -> date | None:
    """FR-VER-08: expiry on or before today is rejected."""
    if isinstance(value, date):
        parsed = value
    else:
        try:
            parsed = date.fromisoformat((value or "").strip())
        except ValueError:
            errors.append(FieldError(field, "Use the date format YYYY-MM-DD"))
            return None
    if parsed <= today:
        errors.append(FieldError(field, "Licence has expired; expiry date must be after today"))
        return None
    return parsed


def check_registration_number(value: str | None, errors: list[FieldError],
                              field: str = "registration_number") -> str | None:
    s = " ".join((value or "").split()).upper()
    if not 1 <= len(s) <= 20:
        errors.append(FieldError(field, "Registration number is required (max 20 characters)"))
        return None
    return s


def check_text(value: str | None, field: str, max_len: int, errors: list[FieldError], label: str) -> str | None:
    s = " ".join((value or "").split())
    if not 1 <= len(s) <= max_len:
        errors.append(FieldError(field, f"{label} is required (max {max_len} characters)"))
        return None
    return s


def check_manufacture_year(value: int | None, current_year: int, errors: list[FieldError],
                           field: str = "manufacture_year") -> int | None:
    if not isinstance(value, int) or isinstance(value, bool) or not MIN_YEAR <= value <= current_year + 1:
        errors.append(FieldError(field, f"Year must be between {MIN_YEAR} and {current_year + 1}"))
        return None
    return value


def check_rejection_reason(value: str | None, errors: list[FieldError], field: str = "reason") -> str | None:
    s = (value or "").strip()
    if not 10 <= len(s) <= 500:
        errors.append(FieldError(field, "Reason must be 10 to 500 characters"))
        return None
    return s


def check_pagination(page: int, page_size: int, errors: list[FieldError]) -> None:
    if page < 1:
        errors.append(FieldError("page", "page must be 1 or more"))
    if not 1 <= page_size <= 50:
        errors.append(FieldError("page_size", "page_size must be between 1 and 50"))
