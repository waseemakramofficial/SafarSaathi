"""Rides (SDD §17.7): estimate, booking, active ride, history, status actions, rating, SOS."""
from fastapi import APIRouter, Depends, Query, Response

from app.core.deps import current_user, estimate_service, ride_service
from app.domain.enums import RideStatus
from app.schemas.requests import BookIn, CancelIn, EstimateIn, RatingIn, SosIn
from app.services.auth_service import CurrentUser
from app.services.estimate_service import EstimateService
from app.services.ride_service import RideService

router = APIRouter(prefix="/rides", tags=["Rides"])


@router.post("/estimate", summary="Route and fare estimate")
def estimate(body: EstimateIn, user: CurrentUser = Depends(current_user),
             svc: EstimateService = Depends(estimate_service)):
    return {"data": svc.estimate(user, body.pickup.model_dump(), body.destination.model_dump())}


@router.post("", status_code=201, summary="Book a ride (fare recalculated on the server)")
def book(body: BookIn, user: CurrentUser = Depends(current_user), svc: RideService = Depends(ride_service)):
    return {"data": svc.book(user, body.pickup.model_dump(), body.destination.model_dump())}


# /active and /history must be declared before /{ride_id}
@router.get("/active", summary="My ride in progress (rider or driver); null when none")
def active(user: CurrentUser = Depends(current_user), svc: RideService = Depends(ride_service)):
    return {"data": svc.active(user)}


@router.get("/history", summary="My ride history")
def history(role: str | None = Query(None), status: str | None = Query(None),
            from_date: str | None = Query(None), to_date: str | None = Query(None),
            page: int = Query(1), page_size: int = Query(20),
            user: CurrentUser = Depends(current_user), svc: RideService = Depends(ride_service)):
    items, meta = svc.history(user, role or None, status or None, from_date, to_date, page, page_size)
    return {"data": items, "meta": meta}


@router.get("/{ride_id}", summary="Ride details (participants only)")
def get_ride(ride_id: str, user: CurrentUser = Depends(current_user), svc: RideService = Depends(ride_service)):
    return {"data": svc.get(user, ride_id)}


@router.post("/{ride_id}/cancel", summary="Cancel (rider, or assigned driver before the trip starts)")
def cancel(ride_id: str, body: CancelIn | None = None, user: CurrentUser = Depends(current_user),
           svc: RideService = Depends(ride_service)):
    return {"data": svc.cancel(user, ride_id, body.reason if body else None)}


@router.post("/{ride_id}/arrived", summary="Driver arrived at pickup")
def arrived(ride_id: str, user: CurrentUser = Depends(current_user), svc: RideService = Depends(ride_service)):
    return {"data": svc.driver_step(user, ride_id, RideStatus.ARRIVED)}


@router.post("/{ride_id}/start", summary="Start the trip")
def start(ride_id: str, user: CurrentUser = Depends(current_user), svc: RideService = Depends(ride_service)):
    return {"data": svc.driver_step(user, ride_id, RideStatus.STARTED)}


@router.post("/{ride_id}/complete", summary="Complete the trip")
def complete(ride_id: str, user: CurrentUser = Depends(current_user), svc: RideService = Depends(ride_service)):
    return {"data": svc.driver_step(user, ride_id, RideStatus.COMPLETED)}


@router.post("/{ride_id}/rating", status_code=201, summary="Rate the other person after a completed ride")
def rate(ride_id: str, body: RatingIn, user: CurrentUser = Depends(current_user),
         svc: RideService = Depends(ride_service)):
    return {"data": svc.rate(user, ride_id, body.stars, body.comment)}


@router.post("/{ride_id}/sos", status_code=201, summary="Raise an SOS alert during a ride")
def sos(ride_id: str, body: SosIn | None = None, user: CurrentUser = Depends(current_user),
        svc: RideService = Depends(ride_service)):
    return {"data": svc.sos(user, ride_id, body.latitude if body else None, body.longitude if body else None)}
