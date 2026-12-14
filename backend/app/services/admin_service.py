"""Admin dashboard counters and document review (FR-ADM-01..07, audit of decisions)."""
from __future__ import annotations

import uuid

from app.core.clock import iso, start_of_today_pkt_utc, utcnow
from app.core.errors import FieldError, conflict, not_found, validation_error
from app.domain import validators as v
from app.domain.entities import AuditLog
from app.domain.enums import DocumentStatus, DocumentType, DriverStatus, Role, RideStatus
from app.integrations.storage import StorageError, StorageProvider
from app.repositories.base import UnitOfWork
from app.services.auth_service import CurrentUser, require_role
from app.services.driver_status_sync import refresh_driver_status
from app.services.presenters import vehicle_dict


class AdminService:
    def __init__(self, uow: UnitOfWork, storage: StorageProvider):
        self.uow = uow
        self.storage = storage

    # ---------------------------------------------------------------- dashboard (FR-ADM-02)
    def summary(self, admin: CurrentUser) -> dict:
        require_role(admin, Role.ADMIN)
        by_status = {s: 0 for s in RideStatus.ALL}
        by_status.update(self.uow.rides.count_by_status())
        return {
            "total_users": self.uow.users.count(),
            "total_riders": self.uow.users.count_with_role(Role.RIDER),
            "total_drivers": self.uow.users.count_with_role(Role.DRIVER),
            "verified_drivers": self.uow.drivers.count_by_status(DriverStatus.VERIFIED),
            "pending_documents": self.uow.documents.count_pending(),
            "rides_today": self.uow.rides.count_since(start_of_today_pkt_utc()),
            "rides_by_status": by_status,
        }

    # ---------------------------------------------------------------- queue (FR-ADM-03)
    def queue(self, admin: CurrentUser, status: str | None = DocumentStatus.PENDING,
              document_type: str | None = None, page: int = 1, page_size: int = 20) -> tuple[list[dict], dict]:
        require_role(admin, Role.ADMIN)
        errors: list[FieldError] = []
        v.check_pagination(page, page_size, errors)
        if status is not None and status not in DocumentStatus.ALL:
            errors.append(FieldError("status", "Unknown status"))
        if document_type is not None and document_type not in DocumentType.ALL:
            errors.append(FieldError("document_type", "Unknown document type"))
        if errors:
            raise validation_error(errors)
        docs, total = self.uow.documents.queue(status, document_type, (page - 1) * page_size, page_size)
        names: dict[uuid.UUID, str] = {}
        items = []
        for doc in docs:
            if doc.user_id not in names:
                user = self.uow.users.get(doc.user_id)
                names[doc.user_id] = user.full_name if user else ""
            items.append({
                "id": str(doc.id),
                "document_type": doc.document_type,
                "user_id": str(doc.user_id),
                "user_name": names[doc.user_id],
                "submitted_at": iso(doc.submitted_at),
                "status": doc.status,
            })
        return items, {"page": page, "page_size": page_size, "total": total}

    # ---------------------------------------------------------------- review detail (FR-ADM-04)
    def detail(self, admin: CurrentUser, document_id: str) -> dict:
        require_role(admin, Role.ADMIN)
        doc = self._get_doc(document_id)
        user = self.uow.users.get(doc.user_id)
        roles = self.uow.users.roles_of(doc.user_id)
        profile = self.uow.drivers.get_profile(doc.user_id)
        cnic_doc = self.uow.documents.latest(doc.user_id, DocumentType.CNIC)
        vehicle = self.uow.drivers.get_vehicle(doc.vehicle_id) if doc.vehicle_id else None
        try:
            file_urls = {"front": self.storage.signed_url(doc.front_file_path),
                         "back": self.storage.signed_url(doc.back_file_path)}
        except StorageError:
            file_urls = {"front": None, "back": None}
        return {
            "id": str(doc.id),
            "document_type": doc.document_type,
            "status": doc.status,
            "document_number": doc.document_number,  # full value: admins only (NFR-PRV-01)
            "expiry_date": doc.expiry_date.isoformat() if doc.expiry_date else None,
            "vehicle": vehicle_dict(vehicle),
            "rejection_reason": doc.rejection_reason,
            "is_latest": doc.is_latest,
            "submitted_at": iso(doc.submitted_at),
            "reviewed_by": str(doc.reviewed_by) if doc.reviewed_by else None,
            "reviewed_at": iso(doc.reviewed_at),
            "file_urls": file_urls,
            "user": {
                "id": str(user.id),
                "full_name": user.full_name,
                "mobile_number": user.mobile_number,
                "email": user.email,
                "status": user.status,
                "roles": roles,
                "created_at": iso(user.created_at),
                "driver_status": profile.status if profile else None,
                "cnic_status": cnic_doc.status if cnic_doc else "NOT_SUBMITTED",
            } if user else None,
        }

    # ---------------------------------------------------------------- decisions (FR-ADM-05..07)
    def approve(self, admin: CurrentUser, document_id: str) -> dict:
        require_role(admin, Role.ADMIN)
        doc = self._get_pending(document_id)
        return self._decide(admin, doc, DocumentStatus.APPROVED, None)

    def reject(self, admin: CurrentUser, document_id: str, reason: str | None) -> dict:
        require_role(admin, Role.ADMIN)
        errors: list[FieldError] = []
        clean_reason = v.check_rejection_reason(reason, errors)
        if errors:
            raise validation_error(errors)
        doc = self._get_pending(document_id)
        return self._decide(admin, doc, DocumentStatus.REJECTED, clean_reason)

    # ---------------------------------------------------------------- helpers
    def _get_doc(self, document_id: str):
        try:
            doc_id = uuid.UUID(str(document_id))
        except ValueError:
            raise not_found("Document not found.")
        doc = self.uow.documents.get(doc_id)
        if doc is None:
            raise not_found("Document not found.")
        return doc

    def _get_pending(self, document_id: str):
        doc = self._get_doc(document_id)
        if doc.status != DocumentStatus.PENDING or not doc.is_latest:
            raise conflict("INVALID_STATE_TRANSITION", "This document has already been reviewed.")
        return doc

    def _decide(self, admin: CurrentUser, doc, status: str, reason: str | None) -> dict:
        now = utcnow()
        doc.status = status
        doc.rejection_reason = reason
        doc.reviewed_by = admin.id
        doc.reviewed_at = now
        self.uow.documents.update(doc)
        driver_status = refresh_driver_status(self.uow, doc.user_id)
        self.uow.audit.add(AuditLog(
            admin_id=admin.id,
            action="DOCUMENT_APPROVED" if status == DocumentStatus.APPROVED else "DOCUMENT_REJECTED",
            target_type="verification_document",
            target_id=str(doc.id),
            details={"document_type": doc.document_type, "user_id": str(doc.user_id),
                     **({"reason": reason} if reason else {})},
            created_at=now,
        ))
        self.uow.commit()
        return {"id": str(doc.id), "status": doc.status, "rejection_reason": doc.rejection_reason,
                "driver_status": driver_status}
