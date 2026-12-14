"""Endpoints 29–33 (SDD §17.8)."""
from fastapi import APIRouter, Depends, Query

from app.core.deps import admin_service, roles_required
from app.domain.enums import Role
from app.schemas.requests import RejectIn
from app.services.admin_service import AdminService
from app.services.auth_service import CurrentUser

router = APIRouter(prefix="/admin", tags=["Admin"])
admin_only = roles_required(Role.ADMIN)


@router.get("/dashboard/summary", summary="Dashboard counters")
def summary(admin: CurrentUser = Depends(admin_only), svc: AdminService = Depends(admin_service)):
    return {"data": svc.summary(admin)}


@router.get("/verifications", summary="Verification queue (oldest first)")
def queue(status: str | None = Query("PENDING"), document_type: str | None = Query(None),
          page: int = Query(1), page_size: int = Query(20),
          admin: CurrentUser = Depends(admin_only), svc: AdminService = Depends(admin_service)):
    items, meta = svc.queue(admin, status or None, document_type or None, page, page_size)
    return {"data": items, "meta": meta}


@router.get("/verifications/{document_id}", summary="Review a submission")
def detail(document_id: str, admin: CurrentUser = Depends(admin_only), svc: AdminService = Depends(admin_service)):
    return {"data": svc.detail(admin, document_id)}


@router.post("/verifications/{document_id}/approve", summary="Approve")
def approve(document_id: str, admin: CurrentUser = Depends(admin_only), svc: AdminService = Depends(admin_service)):
    return {"data": svc.approve(admin, document_id)}


@router.post("/verifications/{document_id}/reject", summary="Reject with a reason (10–500 characters)")
def reject(document_id: str, body: RejectIn, admin: CurrentUser = Depends(admin_only),
           svc: AdminService = Depends(admin_service)):
    return {"data": svc.reject(admin, document_id, body.reason)}


# ================================================================ increment 1b (FR-ADM-08..13)
from app.core.deps import admin_ops_service  # noqa: E402
from app.schemas.requests import FareConfigIn, ResolveSosIn, SettingsIn, UserStatusIn  # noqa: E402
from app.services.admin_ops_service import AdminOpsService  # noqa: E402


@router.get("/users", summary="Search users")
def users(q: str | None = Query(None), role: str | None = Query(None), status: str | None = Query(None),
          page: int = Query(1), page_size: int = Query(20),
          admin: CurrentUser = Depends(admin_only), svc: AdminOpsService = Depends(admin_ops_service)):
    items, meta = svc.users(admin, q, role or None, status or None, page, page_size)
    return {"data": items, "meta": meta}


@router.get("/users/{user_id}", summary="User details")
def user_detail(user_id: str, admin: CurrentUser = Depends(admin_only),
                svc: AdminOpsService = Depends(admin_ops_service)):
    return {"data": svc.user_detail(admin, user_id)}


@router.patch("/users/{user_id}/status", summary="Suspend or reactivate a user")
def user_status(user_id: str, body: UserStatusIn, admin: CurrentUser = Depends(admin_only),
                svc: AdminOpsService = Depends(admin_ops_service)):
    return {"data": svc.set_user_status(admin, user_id, body.status, body.reason)}


@router.get("/rides", summary="All rides")
def rides(status: str | None = Query(None), from_date: str | None = Query(None), to_date: str | None = Query(None),
          page: int = Query(1), page_size: int = Query(20),
          admin: CurrentUser = Depends(admin_only), svc: AdminOpsService = Depends(admin_ops_service)):
    items, meta = svc.rides(admin, status or None, from_date or None, to_date or None, page, page_size)
    return {"data": items, "meta": meta}


@router.get("/rides/{ride_id}", summary="Ride details with status history and offers")
def ride_detail(ride_id: str, admin: CurrentUser = Depends(admin_only),
                svc: AdminOpsService = Depends(admin_ops_service)):
    return {"data": svc.ride_detail(admin, ride_id)}


@router.get("/fare-config", summary="Active fare and recent history")
def fare_config(admin: CurrentUser = Depends(admin_only), svc: AdminOpsService = Depends(admin_ops_service)):
    return {"data": svc.fare_config(admin)}


@router.put("/fare-config", summary="Replace the active fare (new bookings only)")
def set_fare_config(body: FareConfigIn, admin: CurrentUser = Depends(admin_only),
                    svc: AdminOpsService = Depends(admin_ops_service)):
    return {"data": svc.set_fare_config(admin, body.base_fare, body.per_km_rate, body.per_minute_rate,
                                        body.minimum_fare)}


@router.get("/settings", summary="Dispatch settings")
def settings(admin: CurrentUser = Depends(admin_only), svc: AdminOpsService = Depends(admin_ops_service)):
    return {"data": svc.settings(admin)}


@router.put("/settings", summary="Change dispatch settings")
def set_settings(body: SettingsIn, admin: CurrentUser = Depends(admin_only),
                 svc: AdminOpsService = Depends(admin_ops_service)):
    return {"data": svc.set_settings(admin, body.settings)}


@router.get("/audit-logs", summary="Admin audit log")
def audit_logs(page: int = Query(1), page_size: int = Query(20), admin: CurrentUser = Depends(admin_only),
               svc: AdminOpsService = Depends(admin_ops_service)):
    items, meta = svc.audit_logs(admin, page, page_size)
    return {"data": items, "meta": meta}


@router.get("/analytics", summary="Ride analytics")
def analytics(days: int = Query(14), admin: CurrentUser = Depends(admin_only),
              svc: AdminOpsService = Depends(admin_ops_service)):
    return {"data": svc.analytics(admin, days)}


@router.get("/sos", summary="SOS alerts")
def sos_list(status: str | None = Query(None), page: int = Query(1), page_size: int = Query(20),
             admin: CurrentUser = Depends(admin_only), svc: AdminOpsService = Depends(admin_ops_service)):
    items, meta = svc.sos_list(admin, status or None, page, page_size)
    return {"data": items, "meta": meta}


@router.post("/sos/{sos_id}/resolve", summary="Resolve an SOS alert")
def resolve_sos(sos_id: str, body: ResolveSosIn, admin: CurrentUser = Depends(admin_only),
                svc: AdminOpsService = Depends(admin_ops_service)):
    return {"data": svc.resolve_sos(admin, sos_id, body.note)}
