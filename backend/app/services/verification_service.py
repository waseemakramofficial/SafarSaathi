"""Identity and vehicle document submission (FR-VER-01..09, 11, 12; SDD §9.4)."""
from __future__ import annotations

import uuid

from app.core.clock import today_pkt, utcnow
from app.core.errors import AppError, FieldError, conflict, forbidden, not_found, validation_error
from app.domain import validators as v
from app.domain.entities import VerificationDocument, Vehicle
from app.domain.enums import DocumentStatus, DocumentType, Role
from app.domain.files import CheckedImage, Upload, check_image
from app.integrations.storage import StorageError, StorageProvider
from app.repositories.base import UnitOfWork
from app.services.auth_service import CurrentUser, require_role
from app.services.driver_status_sync import refresh_driver_status
from app.services.presenters import document_receipt, document_status_item, vehicle_dict

FOLDERS = {
    DocumentType.CNIC: "cnic",
    DocumentType.DRIVING_LICENCE: "licence",
    DocumentType.VEHICLE_REGISTRATION: "vehicle-registration",
}


class VerificationService:
    def __init__(self, uow: UnitOfWork, storage: StorageProvider, max_bytes: int = 5 * 1024 * 1024):
        self.uow = uow
        self.storage = storage
        self.max_bytes = max_bytes

    # ---------------------------------------------------------------- CNIC (all users)
    def submit_cnic(self, current: CurrentUser, cnic_number: str | None,
                    front: Upload | None, back: Upload | None) -> dict:
        require_role(current, Role.RIDER, Role.DRIVER)
        errors: list[FieldError] = []
        cnic = v.check_cnic(cnic_number, errors)
        self._require_files(errors, front=front, back=back)
        if errors:
            raise validation_error(errors)
        images = self._check_images(front=front, back=back)

        previous = self._previous_or_conflict(current.id, DocumentType.CNIC)
        if self.uow.documents.cnic_in_use(cnic, exclude_user_id=current.id):
            raise conflict("DUPLICATE_RESOURCE", "This CNIC is already registered with another account.")

        doc = VerificationDocument(user_id=current.id, document_type=DocumentType.CNIC, document_number=cnic,
                                   front_file_path=self._store(current, DocumentType.CNIC, images["front"]),
                                   back_file_path=self._store(current, DocumentType.CNIC, images["back"]))
        return self._save(current, doc, previous)

    # ---------------------------------------------------------------- driving licence (drivers)
    def submit_licence(self, current: CurrentUser, licence_number: str | None, expiry_date,
                       front: Upload | None, back: Upload | None = None) -> dict:
        require_role(current, Role.DRIVER)
        errors: list[FieldError] = []
        number = v.check_licence_number(licence_number, errors)
        expiry = v.check_expiry_date(expiry_date, today_pkt(), errors)
        self._require_files(errors, front=front)
        if errors:
            raise validation_error(errors)
        images = self._check_images(front=front, back=back)

        previous = self._previous_or_conflict(current.id, DocumentType.DRIVING_LICENCE)
        doc = VerificationDocument(user_id=current.id, document_type=DocumentType.DRIVING_LICENCE,
                                   document_number=number, expiry_date=expiry,
                                   front_file_path=self._store(current, DocumentType.DRIVING_LICENCE, images["front"]),
                                   back_file_path=self._store(current, DocumentType.DRIVING_LICENCE, images.get("back")))
        return self._save(current, doc, previous)

    # ---------------------------------------------------------------- vehicle (drivers)
    def register_vehicle(self, current: CurrentUser, registration_number: str | None, make: str | None,
                         model: str | None, color: str | None, manufacture_year) -> dict:
        require_role(current, Role.DRIVER)
        errors: list[FieldError] = []
        reg = v.check_registration_number(registration_number, errors)
        make_ = v.check_text(make, "make", 50, errors, "Make")
        model_ = v.check_text(model, "model", 50, errors, "Model")
        color_ = v.check_text(color, "color", 30, errors, "Colour")
        year = v.check_manufacture_year(manufacture_year, utcnow().year, errors)
        if errors:
            raise validation_error(errors)
        if self.uow.drivers.get_active_vehicle(current.id) is not None:
            raise conflict("DUPLICATE_RESOURCE", "You already have a registered vehicle.")
        if self.uow.drivers.active_registration_exists(reg):
            raise conflict("DUPLICATE_RESOURCE", "This registration number is already registered.")
        vehicle = Vehicle(driver_id=current.id, registration_number=reg, make=make_, model=model_,
                          color=color_, manufacture_year=year)
        self.uow.drivers.add_vehicle(vehicle)
        refresh_driver_status(self.uow, current.id)
        self.uow.commit()
        return vehicle_dict(vehicle)

    # ---------------------------------------------------------------- vehicle registration document
    def submit_vehicle_registration(self, current: CurrentUser, vehicle_id: str | None,
                                    front: Upload | None, back: Upload | None = None) -> dict:
        require_role(current, Role.DRIVER)
        errors: list[FieldError] = []
        try:
            vid = uuid.UUID(str(vehicle_id))
        except (ValueError, TypeError):
            vid = None
            errors.append(FieldError("vehicle_id", "A valid vehicle id is required"))
        self._require_files(errors, front=front)
        if errors:
            raise validation_error(errors)
        images = self._check_images(front=front, back=back)

        vehicle = self.uow.drivers.get_vehicle(vid)
        if vehicle is None or vehicle.driver_id != current.id or not vehicle.is_active:
            raise not_found("Vehicle not found.")
        previous = self._previous_or_conflict(current.id, DocumentType.VEHICLE_REGISTRATION, vehicle.id)
        doc = VerificationDocument(user_id=current.id, vehicle_id=vehicle.id,
                                   document_type=DocumentType.VEHICLE_REGISTRATION,
                                   front_file_path=self._store(current, DocumentType.VEHICLE_REGISTRATION, images["front"]),
                                   back_file_path=self._store(current, DocumentType.VEHICLE_REGISTRATION, images.get("back")))
        return self._save(current, doc, previous)

    # ---------------------------------------------------------------- status (owner)
    def status(self, current: CurrentUser) -> dict:
        vehicle = self.uow.drivers.get_active_vehicle(current.id)
        docs = []
        for doc in self.uow.documents.latest_for_user(current.id):
            if doc.document_type == DocumentType.VEHICLE_REGISTRATION and (vehicle is None or doc.vehicle_id != vehicle.id):
                continue
            docs.append(document_status_item(doc))
        order = {t: i for i, t in enumerate(DocumentType.ALL)}
        docs.sort(key=lambda d: order[d["document_type"]])
        profile = self.uow.drivers.get_profile(current.id) if current.has(Role.DRIVER) else None
        return {
            "driver_status": profile.status if profile else None,
            "vehicle": vehicle_dict(vehicle),
            "documents": docs,
        }

    # ---------------------------------------------------------------- helpers
    @staticmethod
    def _require_files(errors: list[FieldError], **uploads: Upload | None) -> None:
        for name, upload in uploads.items():
            if upload is None or not upload.data:
                errors.append(FieldError(f"{name}_image", "Image is required"))

    def _check_images(self, **uploads: Upload | None) -> dict[str, CheckedImage]:
        return {name: check_image(u, self.max_bytes) for name, u in uploads.items() if u is not None and u.data}

    def _previous_or_conflict(self, user_id: uuid.UUID, document_type: str,
                              vehicle_id: uuid.UUID | None = None) -> VerificationDocument | None:
        """FR-VER-07: a new submission is allowed only after the latest one was rejected."""
        previous = self.uow.documents.latest(user_id, document_type, vehicle_id)
        if previous is None or previous.status == DocumentStatus.REJECTED:
            return previous
        if previous.status == DocumentStatus.PENDING:
            raise conflict("DUPLICATE_RESOURCE", "This document is already waiting for review.")
        raise conflict("DUPLICATE_RESOURCE", "This document is already approved.")

    def _store(self, current: CurrentUser, document_type: str, image: CheckedImage | None) -> str | None:
        if image is None:
            return None
        try:
            return self.storage.save_image(str(current.id), FOLDERS[document_type], image)
        except StorageError:
            raise AppError(503, "STORAGE_UNAVAILABLE", "Could not save the file. Please try again.")

    def _save(self, current: CurrentUser, doc: VerificationDocument,
              previous: VerificationDocument | None) -> dict:
        if previous is not None:
            previous.is_latest = False  # kept for audit (FR-VER-07)
            self.uow.documents.update(previous)
        self.uow.documents.add(doc)
        refresh_driver_status(self.uow, current.id)
        self.uow.commit()
        return document_receipt(doc)
