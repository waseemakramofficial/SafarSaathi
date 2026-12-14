"""Place search for pickup/destination fields (TBD-13). Logged-in users only."""
from fastapi import APIRouter, Depends, Query

from app.core.deps import current_user, places_service
from app.services.auth_service import CurrentUser
from app.services.places_service import PlacesService

router = APIRouter(prefix="/places", tags=["Places"])


@router.get("/search", summary="Search places inside the service area (autocomplete)")
def search(q: str = Query(""), lat: float | None = Query(None), lng: float | None = Query(None),
           limit: int = Query(8), user: CurrentUser = Depends(current_user),
           svc: PlacesService = Depends(places_service)):
    return {"data": svc.search(user, q, lat, lng, limit)}


@router.get("/reverse", summary="Address for a map point")
def reverse(lat: float | None = Query(None), lng: float | None = Query(None),
            user: CurrentUser = Depends(current_user), svc: PlacesService = Depends(places_service)):
    return {"data": svc.reverse(user, lat, lng)}
