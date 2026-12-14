"""Change password, profile photo, emergency contacts, fare-split preview."""
from fastapi import APIRouter, Depends, File, Response, UploadFile

from app.core.deps import account_service, current_user
from app.domain.files import Upload
from app.schemas.requests import ChangePasswordIn, ContactIn, SplitIn
from app.services.account_service import PHOTO_MAX_BYTES, AccountService
from app.services.auth_service import CurrentUser

router = APIRouter(tags=["Account"])


@router.post("/auth/change-password", status_code=204, summary="Change password (signs out other devices)")
def change_password(body: ChangePasswordIn, user: CurrentUser = Depends(current_user),
                    svc: AccountService = Depends(account_service)):
    svc.change_password(user, body.current_password, body.new_password)
    return Response(status_code=204)


@router.put("/users/me/photo", summary="Upload profile photo (JPEG/PNG ≤ 2 MB)")
def photo(photo: UploadFile | None = File(None), user: CurrentUser = Depends(current_user),
          svc: AccountService = Depends(account_service)):
    upload = None if photo is None else Upload("photo", photo.file.read(PHOTO_MAX_BYTES + 1), photo.filename)
    return {"data": svc.set_photo(user, upload)}


@router.get("/users/me/emergency-contacts", summary="My emergency contacts")
def contacts(user: CurrentUser = Depends(current_user), svc: AccountService = Depends(account_service)):
    return {"data": svc.contacts(user)}


@router.post("/users/me/emergency-contacts", status_code=201, summary="Add an emergency contact (max 3)")
def add_contact(body: ContactIn, user: CurrentUser = Depends(current_user),
                svc: AccountService = Depends(account_service)):
    return {"data": svc.add_contact(user, body.name, body.mobile_number, body.relationship)}


@router.delete("/users/me/emergency-contacts/{contact_id}", status_code=204, summary="Remove an emergency contact")
def delete_contact(contact_id: str, user: CurrentUser = Depends(current_user),
                   svc: AccountService = Depends(account_service)):
    svc.delete_contact(user, contact_id)
    return Response(status_code=204)


@router.post("/fares/split-preview", summary="Shared-ride fare split preview (2–4 passengers)")
def split_preview(body: SplitIn, user: CurrentUser = Depends(current_user),
                  svc: AccountService = Depends(account_service)):
    return {"data": svc.split_preview(user, body.distance_meters, body.duration_seconds,
                                      [p.model_dump() for p in body.passengers], body.discount_percent)}
