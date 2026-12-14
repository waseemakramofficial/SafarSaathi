"""Registration, login, token refresh/rotation, logout, access-token authentication
(FR-AUTH-01..08, 13; SDD §9.1, §18.1)."""
from __future__ import annotations

import uuid
from dataclasses import dataclass

from app.core.clock import utcnow
from app.core.errors import AppError, FieldError, conflict, forbidden, unauthorized, validation_error
from app.core.security import PasswordHasher, TokenManager, hash_refresh_token, new_refresh_token
from app.domain import validators as v
from app.domain.entities import RefreshToken, User
from app.domain.enums import Role, UserStatus
from app.repositories.base import UnitOfWork
from app.services.presenters import user_public

INVALID_CREDENTIALS = "Mobile number or password is incorrect."


@dataclass
class CurrentUser:
    user: User
    roles: list[str]

    @property
    def id(self) -> uuid.UUID:
        return self.user.id

    def has(self, role: str) -> bool:
        return role in self.roles


class AuthService:
    def __init__(self, uow: UnitOfWork, hasher: PasswordHasher, tokens: TokenManager):
        self.uow = uow
        self.hasher = hasher
        self.tokens = tokens

    # ---------------------------------------------------------------- register
    def register(self, full_name: str | None, mobile_number: str | None, password: str | None,
                 email: str | None = None) -> dict:
        errors: list[FieldError] = []
        name = v.check_full_name(full_name, errors)
        mobile = v.check_mobile(mobile_number, errors)
        pw = v.check_password(password, errors)
        mail = v.check_email(email, errors)
        if errors:
            raise validation_error(errors)

        if self.uow.users.get_by_mobile(mobile):
            raise conflict("DUPLICATE_RESOURCE", "This mobile number is already registered.")
        if mail and self.uow.users.email_taken(mail):
            raise conflict("DUPLICATE_RESOURCE", "This email is already registered.")

        user = User(full_name=name, mobile_number=mobile, email=mail, password_hash=self.hasher.hash(pw))
        self.uow.users.add(user)
        self.uow.users.add_role(user.id, Role.RIDER)
        self.uow.commit()
        return user_public(user, [Role.RIDER])

    # ---------------------------------------------------------------- login
    def login(self, mobile_number: str | None, password: str | None, device_info: str | None = None) -> dict:
        mobile = v.normalise_mobile(mobile_number)
        user = self.uow.users.get_by_mobile(mobile) if mobile else None
        if user is None or not password or not self.hasher.verify(password, user.password_hash):
            raise unauthorized("AUTH_INVALID_CREDENTIALS", INVALID_CREDENTIALS)
        if user.status == UserStatus.SUSPENDED:
            raise forbidden("ACCOUNT_SUSPENDED", "Your account is suspended. Please contact support.")

        roles = self.uow.users.roles_of(user.id)
        user.last_login_at = utcnow()
        user.updated_at = user.last_login_at
        self.uow.users.update(user)
        pair = self._issue_pair(user, roles, device_info)
        self.uow.commit()
        pair["user"] = {"id": str(user.id), "full_name": user.full_name,
                        "roles": user_public(user, roles)["roles"]}
        return pair

    # ---------------------------------------------------------------- refresh
    def refresh(self, refresh_token: str | None) -> dict:
        if not refresh_token:
            raise unauthorized("TOKEN_INVALID", "Please log in again.")
        stored = self.uow.tokens.get_by_hash(hash_refresh_token(refresh_token))
        now = utcnow()
        if stored is None:
            raise unauthorized("TOKEN_INVALID", "Please log in again.")
        if stored.revoked_at is not None:
            # Reuse of a rotated/revoked token: assume theft, end every session (SDD §9.1).
            self.uow.tokens.revoke_all(stored.user_id, now)
            self.uow.commit()
            raise unauthorized("TOKEN_INVALID", "Please log in again.")
        if stored.expires_at <= now:
            raise unauthorized("TOKEN_EXPIRED", "Your session has expired. Please log in again.")
        user = self.uow.users.get(stored.user_id)
        if user is None:
            raise unauthorized("TOKEN_INVALID", "Please log in again.")
        if user.status == UserStatus.SUSPENDED:
            raise forbidden("ACCOUNT_SUSPENDED", "Your account is suspended. Please contact support.")

        roles = self.uow.users.roles_of(user.id)
        pair, new_token = self._issue_pair(user, roles, stored.device_info, return_entity=True)
        stored.revoked_at = now
        stored.replaced_by = new_token.id
        self.uow.tokens.update(stored)
        self.uow.commit()
        return pair

    # ---------------------------------------------------------------- logout
    def logout(self, current: CurrentUser, refresh_token: str | None) -> None:
        changed = False
        if refresh_token:
            stored = self.uow.tokens.get_by_hash(hash_refresh_token(refresh_token))
            if stored and stored.user_id == current.id and stored.revoked_at is None:
                stored.revoked_at = utcnow()
                self.uow.tokens.update(stored)
                changed = True
        if current.has("driver") and not self.uow.rides.active_for_driver(current.id):
            # FR-DRV-12: a driver who logs out is no longer available for offers.
            from app.services.driver_service import DriverService
            from app.services.ride_service import RideService
            from app.integrations.directions import FallbackDirections
            DriverService(self.uow, RideService(self.uow, FallbackDirections())).go_offline_quietly(current.id)
            changed = True
        if changed:
            self.uow.commit()

    # ---------------------------------------------------------------- authenticate (guard)
    def authenticate(self, access_token: str | None) -> CurrentUser:
        if not access_token:
            raise unauthorized("TOKEN_INVALID", "Please log in.")
        claims = self.tokens.decode_access_token(access_token)
        try:
            user_id = uuid.UUID(claims["sub"])
        except (ValueError, TypeError):
            raise unauthorized("TOKEN_INVALID", "Please log in again.")
        user = self.uow.users.get(user_id)
        if user is None:
            raise unauthorized("TOKEN_INVALID", "Please log in again.")
        if user.status == UserStatus.SUSPENDED:
            raise forbidden("ACCOUNT_SUSPENDED", "Your account is suspended. Please contact support.")
        # Roles come from the database, not from the client or a stale token (SDD §18.6).
        return CurrentUser(user, self.uow.users.roles_of(user.id))

    # ---------------------------------------------------------------- helpers
    def _issue_pair(self, user: User, roles: list[str], device_info: str | None, return_entity: bool = False):
        access, expires_in = self.tokens.create_access_token(str(user.id), roles)
        raw = new_refresh_token()
        entity = RefreshToken(user_id=user.id, token_hash=hash_refresh_token(raw),
                              expires_at=self.tokens.refresh_expiry(),
                              device_info=(device_info or None) and device_info[:200])
        self.uow.tokens.add(entity)
        pair = {"access_token": access, "refresh_token": raw, "token_type": "Bearer", "expires_in": expires_in}
        return (pair, entity) if return_entity else pair


def require_role(current: CurrentUser, *roles: str) -> None:
    """403 unless the user holds at least one of the roles (FR-AUTH-07)."""
    if not any(current.has(r) for r in roles):
        raise AppError(403, "FORBIDDEN", "You are not allowed to do this.")
