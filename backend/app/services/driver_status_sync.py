"""Keeps driver_profiles.status in step with the latest documents (FR-ADM-07)."""
from __future__ import annotations

import uuid

from app.core.clock import utcnow
from app.domain.driver_status import derive_driver_status
from app.domain.enums import DocumentType
from app.repositories.base import UnitOfWork


def latest_status(uow: UnitOfWork, user_id: uuid.UUID, document_type: str, vehicle_id=None) -> str | None:
    doc = uow.documents.latest(user_id, document_type, vehicle_id)
    return doc.status if doc else None


def refresh_driver_status(uow: UnitOfWork, user_id: uuid.UUID) -> str | None:
    """Recompute and store the driver status. Returns it, or None if the user is not a driver."""
    profile = uow.drivers.get_profile(user_id)
    if profile is None:
        return None
    vehicle = uow.drivers.get_active_vehicle(user_id)
    status = derive_driver_status(
        latest_status(uow, user_id, DocumentType.CNIC),
        latest_status(uow, user_id, DocumentType.DRIVING_LICENCE),
        latest_status(uow, user_id, DocumentType.VEHICLE_REGISTRATION, vehicle.id) if vehicle else None,
    )
    if status != profile.status:
        profile.status = status
        profile.updated_at = utcnow()
        if status != "VERIFIED":
            profile.is_available = False  # DB check: only VERIFIED drivers may be available
        uow.drivers.update_profile(profile)
    return status
