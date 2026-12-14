"""Endpoints 10–14 (SDD §17.5). Uploads are multipart/form-data."""
from fastapi import APIRouter, Depends, File, Form, UploadFile

from app.core.config import Settings, get_settings
from app.core.deps import current_user, verification_service
from app.domain.files import Upload
from app.schemas.requests import VehicleIn
from app.services.auth_service import CurrentUser
from app.services.verification_service import VerificationService

router = APIRouter(tags=["Verification"])


def _read(field: str, file: UploadFile | None, limit: int) -> Upload | None:
    """Reads at most limit+1 bytes: enough to detect 'too large' without loading huge files."""
    if file is None:
        return None
    return Upload(field=field, data=file.file.read(limit + 1), filename=file.filename)


@router.post("/verification/cnic", status_code=201, summary="Submit CNIC (all users)")
def submit_cnic(cnic_number: str | None = Form(None), front_image: UploadFile | None = File(None),
                back_image: UploadFile | None = File(None), user: CurrentUser = Depends(current_user),
                svc: VerificationService = Depends(verification_service),
                settings: Settings = Depends(get_settings)):
    limit = settings.max_document_bytes
    return {"data": svc.submit_cnic(user, cnic_number, _read("front_image", front_image, limit),
                                    _read("back_image", back_image, limit))}


@router.post("/verification/driving-licence", status_code=201, summary="Submit driving licence (drivers)")
def submit_licence(licence_number: str | None = Form(None), expiry_date: str | None = Form(None),
                   front_image: UploadFile | None = File(None), back_image: UploadFile | None = File(None),
                   user: CurrentUser = Depends(current_user),
                   svc: VerificationService = Depends(verification_service),
                   settings: Settings = Depends(get_settings)):
    limit = settings.max_document_bytes
    return {"data": svc.submit_licence(user, licence_number, expiry_date, _read("front_image", front_image, limit),
                                       _read("back_image", back_image, limit))}


@router.post("/driver/vehicle", status_code=201, tags=["Driver"], summary="Register vehicle (drivers)")
def register_vehicle(body: VehicleIn, user: CurrentUser = Depends(current_user),
                     svc: VerificationService = Depends(verification_service)):
    return {"data": svc.register_vehicle(user, body.registration_number, body.make, body.model, body.color,
                                         body.manufacture_year)}


@router.post("/verification/vehicle-registration", status_code=201, summary="Submit vehicle registration document")
def submit_vehicle_registration(vehicle_id: str | None = Form(None), front_image: UploadFile | None = File(None),
                                back_image: UploadFile | None = File(None),
                                user: CurrentUser = Depends(current_user),
                                svc: VerificationService = Depends(verification_service),
                                settings: Settings = Depends(get_settings)):
    limit = settings.max_document_bytes
    return {"data": svc.submit_vehicle_registration(user, vehicle_id, _read("front_image", front_image, limit),
                                                    _read("back_image", back_image, limit))}


@router.get("/verification/status", summary="Own verification status")
def verification_status(user: CurrentUser = Depends(current_user),
                        svc: VerificationService = Depends(verification_service)):
    return {"data": svc.status(user)}
