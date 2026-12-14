"""Profile and roles (FR-PRF-01, 02, 05; FR-ROL-01..03, 06)."""
from __future__ import annotations

from app.core.clock import utcnow
from app.core.errors import FieldError, conflict, forbidden, validation_error
from app.domain import validators as v
from app.domain.entities import DriverProfile
from app.domain.enums import DocumentType, Role
from app.repositories.base import UnitOfWork
from app.services.auth_service import CurrentUser
from app.services.driver_status_sync import refresh_driver_status
from app.services.presenters import rating_summary, signed_url, user_public, vehicle_dict

_UNSET = object()


class ProfileService:
    def __init__(self, uow: UnitOfWork, storage=None):
        self.uow = uow
        self.storage = storage

    def get_me(self, current: CurrentUser) -> dict:
        user = current.user
        data = user_public(user, current.roles)
        data["photo_url"] = signed_url(self.storage, user.profile_photo_path)
        data["rating"] = rating_summary(self.uow, user.id)
        cnic = self.uow.documents.latest(user.id, DocumentType.CNIC)
        data["cnic_status"] = cnic.status if cnic else "NOT_SUBMITTED"
        data["driver"] = None
        if current.has(Role.DRIVER):
            profile = self.uow.drivers.get_profile(user.id)
            if profile is not None:
                data["driver"] = {
                    "status": profile.status,
                    "is_available": profile.is_available,
                    "vehicle": vehicle_dict(self.uow.drivers.get_active_vehicle(user.id)),
                }
        return data

    def update_me(self, current: CurrentUser, full_name=_UNSET, email=_UNSET) -> dict:
        """Only name and email are editable; roles/status are rejected by the request schema."""
        errors: list[FieldError] = []
        user = current.user
        new_name = user.full_name
        new_email = user.email
        if full_name is not _UNSET:
            new_name = v.check_full_name(full_name, errors)
        if email is not _UNSET:
            new_email = v.check_email(email, errors)
        if errors:
            raise validation_error(errors)
        if new_email and new_email != (user.email or "").lower() and self.uow.users.email_taken(new_email, user.id):
            raise conflict("DUPLICATE_RESOURCE", "This email is already registered.")
        user.full_name = new_name
        user.email = new_email
        user.updated_at = utcnow()
        self.uow.users.update(user)
        self.uow.commit()
        return self.get_me(current)

    def apply_for_driver(self, current: CurrentUser) -> dict:
        if current.has(Role.ADMIN) or not current.has(Role.RIDER):
            raise forbidden(message="Only rider accounts can apply to drive.")  # FR-ROL-06
        if current.has(Role.DRIVER):
            raise conflict("DUPLICATE_RESOURCE", "You are already registered as a driver.")
        self.uow.users.add_role(current.id, Role.DRIVER)
        if self.uow.drivers.get_profile(current.id) is None:
            self.uow.drivers.add_profile(DriverProfile(user_id=current.id))
        status = refresh_driver_status(self.uow, current.id)
        self.uow.commit()
        current.roles.append(Role.DRIVER)
        return {"roles": user_public(current.user, current.roles)["roles"], "driver_status": status}
