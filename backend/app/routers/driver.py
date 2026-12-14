"""Driver availability, location and offers (SDD §17.6)."""
from fastapi import APIRouter, Depends, Response

from app.core.deps import driver_service, roles_required
from app.domain.enums import Role
from app.schemas.requests import AvailabilityIn, LocationIn, RejectOfferIn
from app.services.auth_service import CurrentUser
from app.services.driver_service import DriverService

router = APIRouter(prefix="/driver", tags=["Driver"])
driver_only = roles_required(Role.DRIVER)


@router.get("/status", summary="Online status and rating")
def status(user: CurrentUser = Depends(driver_only), svc: DriverService = Depends(driver_service)):
    return {"data": svc.status(user)}


@router.put("/availability", summary="Go online / offline")
def availability(body: AvailabilityIn, user: CurrentUser = Depends(driver_only),
                 svc: DriverService = Depends(driver_service)):
    return {"data": svc.set_availability(user, body.is_available)}


@router.put("/location", status_code=204, summary="Send current location (every ~10 s while online)")
def location(body: LocationIn, user: CurrentUser = Depends(driver_only), svc: DriverService = Depends(driver_service)):
    svc.update_location(user, body.latitude, body.longitude)
    return Response(status_code=204)


@router.get("/offers/current", summary="Current ride offer (poll every 5 s); null when none")
def current_offer(user: CurrentUser = Depends(driver_only), svc: DriverService = Depends(driver_service)):
    return {"data": svc.current_offer(user)}


@router.post("/offers/{offer_id}/accept", summary="Accept an offer")
def accept(offer_id: str, user: CurrentUser = Depends(driver_only), svc: DriverService = Depends(driver_service)):
    return {"data": svc.accept(user, offer_id)}


@router.post("/offers/{offer_id}/reject", status_code=204, summary="Decline an offer")
def reject(offer_id: str, body: RejectOfferIn | None = None, user: CurrentUser = Depends(driver_only),
           svc: DriverService = Depends(driver_service)):
    svc.reject(user, offer_id, body.reason if body else None)
    return Response(status_code=204)
