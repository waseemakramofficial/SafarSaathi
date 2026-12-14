"""Change password, profile photo, emergency contacts, fare-split preview
(FR-AUTH-10, FR-PRF-03, AC-PRF-02; proposal §7.1, §7.4)."""
from __future__ import annotations

import uuid
from decimal import Decimal, InvalidOperation

from app.core.clock import utcnow
from app.core.errors import AppError, FieldError, conflict, not_found, unauthorized, validation_error
from app.core.security import PasswordHasher
from app.domain import validators as v
from app.domain.entities import EmergencyContact
from app.domain.fare import FareRates
from app.domain.fare_split import Passenger, split_fare
from app.domain.files import Upload, check_image
from app.integrations.storage import StorageError, StorageProvider
from app.repositories.base import UnitOfWork
from app.services.auth_service import CurrentUser
from app.services.presenters import iso_or_none, signed_url

PHOTO_MAX_BYTES = 2 * 1024 * 1024  # FR-PRF-03
MAX_CONTACTS = 3


class AccountService:
    def __init__(self, uow: UnitOfWork, hasher: PasswordHasher | None = None, storage: StorageProvider | None = None):
        self.uow = uow
        self.hasher = hasher
        self.storage = storage

    # ---------------------------------------------------------------- password (FR-AUTH-10)
    def change_password(self, current: CurrentUser, current_password: str | None, new_password: str | None) -> None:
        if not current_password or not self.hasher.verify(current_password, current.user.password_hash):
            raise unauthorized("AUTH_INVALID_CREDENTIALS", "Your current password is incorrect.")
        errors: list[FieldError] = []
        pw = v.check_password(new_password, errors, field="new_password")
        if pw is not None and pw == current_password:
            errors.append(FieldError("new_password", "Choose a password you have not just used"))
        if errors:
            raise validation_error(errors)
        user = current.user
        user.password_hash = self.hasher.hash(pw)
        user.updated_at = utcnow()
        self.uow.users.update(user)
        self.uow.tokens.revoke_all(user.id, utcnow())  # sign out every device
        self.uow.commit()

    # ---------------------------------------------------------------- photo (FR-PRF-03)
    def set_photo(self, current: CurrentUser, upload: Upload | None) -> dict:
        if upload is None or not upload.data:
            raise validation_error([FieldError("photo", "Choose a photo")])
        image = check_image(Upload("photo", upload.data, upload.filename), PHOTO_MAX_BYTES)
        try:
            path = self.storage.save_image(str(current.id), "profile", image)
        except StorageError:
            raise AppError(503, "STORAGE_UNAVAILABLE", "Could not save the photo. Please try again.")
        user = current.user
        user.profile_photo_path = path
        user.updated_at = utcnow()
        self.uow.users.update(user)
        self.uow.commit()
        return {"photo_url": signed_url(self.storage, path)}

    # ---------------------------------------------------------------- emergency contacts
    def contacts(self, current: CurrentUser) -> list[dict]:
        return [_contact(c) for c in self.uow.contacts.for_user(current.id)]

    def add_contact(self, current: CurrentUser, name, mobile_number, relationship=None) -> dict:
        errors: list[FieldError] = []
        clean_name = v.check_full_name(name, errors, field="name")
        mobile = v.check_mobile(mobile_number, errors)
        rel = " ".join((relationship or "").split()) or None
        if rel and len(rel) > 30:
            errors.append(FieldError("relationship", "At most 30 characters"))
        if errors:
            raise validation_error(errors)
        existing = self.uow.contacts.for_user(current.id)
        if len(existing) >= MAX_CONTACTS:
            raise conflict("LIMIT_REACHED", f"You can save up to {MAX_CONTACTS} emergency contacts.")
        if any(c.mobile_number == mobile for c in existing):
            raise conflict("DUPLICATE_RESOURCE", "This number is already saved.")
        if mobile == current.user.mobile_number:
            raise validation_error([FieldError("mobile_number", "Add someone else's number")])
        contact = EmergencyContact(user_id=current.id, name=clean_name, mobile_number=mobile, relationship=rel)
        self.uow.contacts.add(contact)
        self.uow.commit()
        return _contact(contact)

    def delete_contact(self, current: CurrentUser, contact_id) -> None:
        try:
            cid = uuid.UUID(str(contact_id))
        except (ValueError, TypeError):
            raise not_found("Contact not found.")
        contact = self.uow.contacts.get(cid)
        if contact is None or contact.user_id != current.id:
            raise not_found("Contact not found.")
        self.uow.contacts.delete(cid)
        self.uow.commit()

    # ---------------------------------------------------------------- fare split preview (proposal §7.4)
    def split_preview(self, current: CurrentUser, distance_meters, duration_seconds, passengers,
                      discount_percent=10) -> dict:
        errors: list[FieldError] = []
        if not isinstance(distance_meters, int) or not 500 <= distance_meters <= 100_000:
            errors.append(FieldError("distance_meters", "Route distance must be 500 m to 100 km"))
        if not isinstance(duration_seconds, int) or not 60 <= duration_seconds <= 4 * 3600:
            errors.append(FieldError("duration_seconds", "Duration must be 1 minute to 4 hours"))
        try:
            discount = Decimal(str(discount_percent))
            if not Decimal(0) <= discount <= Decimal(50):
                raise InvalidOperation
        except (InvalidOperation, ValueError):
            discount = Decimal(10)
            errors.append(FieldError("discount_percent", "Discount must be 0 to 50"))
        people: list[Passenger] = []
        if not isinstance(passengers, list) or not 2 <= len(passengers) <= 4:
            errors.append(FieldError("passengers", "Add 2 to 4 passengers"))
        else:
            for i, p in enumerate(passengers):
                label = str(p.get("label") or f"Passenger {i + 1}")[:30]
                a, b = p.get("pickup_at_m"), p.get("dropoff_at_m")
                if not (isinstance(a, int) and isinstance(b, int) and isinstance(distance_meters, int)
                        and 0 <= a < b <= distance_meters):
                    errors.append(FieldError(f"passengers.{i}", "Pickup must come before drop-off, within the route"))
                else:
                    people.append(Passenger(label, a, b))
            if len({p.label for p in people}) != len(people):
                errors.append(FieldError("passengers", "Give each passenger a different name"))
        if errors:
            raise validation_error(errors)
        config = self.uow.fares.active()
        if config is None:
            raise AppError(503, "FARE_NOT_CONFIGURED", "Fares are not configured yet.")
        rates = FareRates(config.base_fare, config.per_km_rate, config.per_minute_rate, config.minimum_fare, config.currency)
        shares = split_fare(distance_meters, duration_seconds, people, rates, discount)
        return {"route": {"distance_meters": distance_meters, "duration_seconds": duration_seconds},
                "discount_percent": float(discount), "currency": config.currency,
                "passengers": [s.as_dict() for s in shares],
                "driver_receives": float(sum(s.shared_fare for s in shares))}


def _contact(c: EmergencyContact) -> dict:
    return {"id": str(c.id), "name": c.name, "mobile_number": c.mobile_number, "relationship": c.relationship,
            "created_at": iso_or_none(c.created_at)}
