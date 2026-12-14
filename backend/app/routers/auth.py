"""Endpoints 1–4 (SDD §17.3)."""
from fastapi import APIRouter, Depends, Response

from app.core.deps import auth_service, current_user
from app.schemas.requests import LoginIn, RefreshIn, RegisterIn
from app.services.auth_service import AuthService, CurrentUser

router = APIRouter(prefix="/auth", tags=["Auth"])


@router.post("/register", status_code=201, summary="Create account (rider role)")
def register(body: RegisterIn, svc: AuthService = Depends(auth_service)):
    return {"data": svc.register(body.full_name, body.mobile_number, body.password, body.email)}


@router.post("/login", summary="Log in with mobile number and password")
def login(body: LoginIn, svc: AuthService = Depends(auth_service)):
    return {"data": svc.login(body.mobile_number, body.password, body.device_info)}


@router.post("/refresh", summary="Rotate tokens")
def refresh(body: RefreshIn, svc: AuthService = Depends(auth_service)):
    return {"data": svc.refresh(body.refresh_token)}


@router.post("/logout", status_code=204, summary="Revoke refresh token")
def logout(body: RefreshIn, user: CurrentUser = Depends(current_user), svc: AuthService = Depends(auth_service)):
    svc.logout(user, body.refresh_token)
    return Response(status_code=204)
