"""Endpoints 6, 7, 9 (SDD §17.4)."""
from fastapi import APIRouter, Depends

from app.core.deps import current_user, profile_service
from app.schemas.requests import ProfilePatchIn
from app.services.auth_service import CurrentUser
from app.services.profile_service import ProfileService

router = APIRouter(prefix="/users", tags=["Profile"])


@router.get("/me", summary="View own profile")
def get_me(user: CurrentUser = Depends(current_user), svc: ProfileService = Depends(profile_service)):
    return {"data": svc.get_me(user)}


@router.patch("/me", summary="Update name and/or email")
def patch_me(body: ProfilePatchIn, user: CurrentUser = Depends(current_user),
             svc: ProfileService = Depends(profile_service)):
    return {"data": svc.update_me(user, **body.model_dump(exclude_unset=True))}


@router.post("/me/roles/driver", status_code=201, summary="Apply for the driver role")
def become_driver(user: CurrentUser = Depends(current_user), svc: ProfileService = Depends(profile_service)):
    return {"data": svc.apply_for_driver(user)}
