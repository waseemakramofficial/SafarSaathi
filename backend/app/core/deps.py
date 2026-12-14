"""FastAPI dependencies: unit of work, services, current user, role guards.

Tests replace get_uow / get_storage / get_directions / get_hasher through
app.dependency_overrides.
"""
from __future__ import annotations

from functools import lru_cache
from typing import Iterator

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import Settings, get_settings
from app.core.security import BcryptHasher, PasswordHasher, TokenManager
from app.integrations.directions import DirectionsProvider, FallbackDirections, GoogleDirections, OsrmDirections
from app.integrations.places import NoPlaces, PhotonPlaces, PlacesProvider
from app.integrations.storage import LocalStorage, StorageProvider, SupabaseStorage
from app.repositories.base import UnitOfWork
from app.services.admin_service import AdminService
from app.services.auth_service import AuthService, CurrentUser, require_role
from app.services.estimate_service import EstimateService
from app.services.places_service import PlacesService
from app.services.profile_service import ProfileService
from app.services.verification_service import VerificationService
from app.services.account_service import AccountService
from app.services.admin_ops_service import AdminOpsService
from app.services.driver_service import DriverService
from app.services.ride_service import RideService

_bearer = HTTPBearer(auto_error=False)


# ---------------------------------------------------------------- infrastructure
def get_uow() -> Iterator[UnitOfWork]:
    from app.repositories.sql.database import get_session_factory
    from app.repositories.sql.repos import SqlUnitOfWork

    uow = SqlUnitOfWork(get_session_factory()())
    try:
        yield uow
    finally:
        uow.rollback()  # no-op after a successful commit
        uow.close()


@lru_cache
def get_token_manager() -> TokenManager:
    s = get_settings()
    return TokenManager(s.jwt_secret, s.access_token_ttl_minutes, s.refresh_token_ttl_days)


@lru_cache
def get_hasher() -> PasswordHasher:
    return BcryptHasher()


@lru_cache
def get_storage() -> StorageProvider:
    s = get_settings()
    if s.storage_provider == "supabase":
        return SupabaseStorage(s.supabase_url, s.supabase_service_key, s.supabase_bucket, s.signed_url_ttl_seconds)
    return LocalStorage(s.local_storage_dir, s.public_base_url, get_token_manager(), s.signed_url_ttl_seconds)


@lru_cache
def get_directions() -> DirectionsProvider:
    s = get_settings()
    if s.directions_provider == "google":
        return GoogleDirections(s.google_directions_api_key, timeout=s.external_timeout_seconds, retries=1)
    if s.directions_provider == "osrm":
        return OsrmDirections(s.osrm_url, timeout=s.external_timeout_seconds, retries=1)
    return FallbackDirections()


@lru_cache
def get_places() -> PlacesProvider:
    s = get_settings()
    if s.places_provider == "photon":
        return PhotonPlaces(s.photon_url, timeout=s.external_timeout_seconds)
    return NoPlaces()


# ---------------------------------------------------------------- services
def auth_service(uow: UnitOfWork = Depends(get_uow), hasher: PasswordHasher = Depends(get_hasher),
                 tokens: TokenManager = Depends(get_token_manager)) -> AuthService:
    return AuthService(uow, hasher, tokens)


def profile_service(uow: UnitOfWork = Depends(get_uow), storage: StorageProvider = Depends(get_storage)) -> ProfileService:
    return ProfileService(uow, storage)


def ride_service(uow: UnitOfWork = Depends(get_uow), directions: DirectionsProvider = Depends(get_directions),
                 storage: StorageProvider = Depends(get_storage), settings: Settings = Depends(get_settings)) -> RideService:
    return RideService(uow, directions, storage, settings.require_cnic_for_booking)


def driver_service(uow: UnitOfWork = Depends(get_uow), rides: RideService = Depends(ride_service)) -> DriverService:
    return DriverService(uow, rides)


def account_service(uow: UnitOfWork = Depends(get_uow), hasher: PasswordHasher = Depends(get_hasher),
                    storage: StorageProvider = Depends(get_storage)) -> AccountService:
    return AccountService(uow, hasher, storage)


def admin_ops_service(uow: UnitOfWork = Depends(get_uow),
                      storage: StorageProvider = Depends(get_storage)) -> AdminOpsService:
    return AdminOpsService(uow, storage)


def verification_service(uow: UnitOfWork = Depends(get_uow), storage: StorageProvider = Depends(get_storage),
                         settings: Settings = Depends(get_settings)) -> VerificationService:
    return VerificationService(uow, storage, settings.max_document_bytes)


def admin_service(uow: UnitOfWork = Depends(get_uow),
                  storage: StorageProvider = Depends(get_storage)) -> AdminService:
    return AdminService(uow, storage)


def estimate_service(uow: UnitOfWork = Depends(get_uow), directions: DirectionsProvider = Depends(get_directions),
                     settings: Settings = Depends(get_settings)) -> EstimateService:
    return EstimateService(uow, directions, settings.require_cnic_for_booking)


def places_service(uow: UnitOfWork = Depends(get_uow), places: PlacesProvider = Depends(get_places)) -> PlacesService:
    return PlacesService(uow, places)


# ---------------------------------------------------------------- authentication / authorization
def current_user(request: Request,
                 creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
                 auth: AuthService = Depends(auth_service)) -> CurrentUser:
    user = auth.authenticate(creds.credentials if creds else None)
    request.state.user_id = str(user.id)  # for request logs (NFR-OBS-01)
    return user


def roles_required(*roles: str):
    def guard(user: CurrentUser = Depends(current_user)) -> CurrentUser:
        require_role(user, *roles)
        return user
    return guard
