"""Password hashing, JWT access tokens, refresh tokens and signed file tokens (SDD §9.1, §18)."""
from __future__ import annotations

import hashlib
import secrets
from datetime import datetime, timedelta
from typing import Callable, Protocol

import jwt

from app.core.clock import utcnow
from app.core.errors import unauthorized


class PasswordHasher(Protocol):
    def hash(self, password: str) -> str: ...
    def verify(self, password: str, password_hash: str) -> bool: ...


class BcryptHasher:
    """bcrypt, cost 12 (TBD-03 decided: bcrypt). bcrypt reads at most 72 bytes."""

    def __init__(self, rounds: int = 12):
        self.rounds = rounds

    def hash(self, password: str) -> str:
        import bcrypt

        return bcrypt.hashpw(password.encode("utf-8")[:72], bcrypt.gensalt(self.rounds)).decode("ascii")

    def verify(self, password: str, password_hash: str) -> bool:
        import bcrypt

        try:
            return bcrypt.checkpw(password.encode("utf-8")[:72], password_hash.encode("ascii"))
        except ValueError:
            return False


def hash_refresh_token(token: str) -> str:
    """SHA-256 hex (64 chars) – only this is stored (FR-AUTH-05)."""
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def new_refresh_token() -> str:
    return secrets.token_urlsafe(48)


class TokenManager:
    ALGORITHM = "HS256"

    def __init__(self, secret: str, access_ttl_minutes: int = 15, refresh_ttl_days: int = 7,
                 now: Callable[[], datetime] = utcnow):
        self.secret = secret
        self.access_ttl = timedelta(minutes=access_ttl_minutes)
        self.refresh_ttl = timedelta(days=refresh_ttl_days)
        self.now = now

    # ---- access tokens --------------------------------------------------------------
    def create_access_token(self, user_id: str, roles: list[str]) -> tuple[str, int]:
        issued = self.now()
        claims = {
            "sub": str(user_id),
            "roles": list(roles),
            "type": "access",
            "iat": int(issued.timestamp()),
            "exp": int((issued + self.access_ttl).timestamp()),
            "jti": secrets.token_hex(8),
        }
        return jwt.encode(claims, self.secret, algorithm=self.ALGORITHM), int(self.access_ttl.total_seconds())

    def decode_access_token(self, token: str) -> dict:
        try:
            claims = jwt.decode(token, self.secret, algorithms=[self.ALGORITHM],
                                options={"require": ["exp", "sub", "type"]})
        except jwt.ExpiredSignatureError:
            raise unauthorized("TOKEN_EXPIRED", "Your session has expired.")
        except jwt.PyJWTError:
            raise unauthorized("TOKEN_INVALID", "Please log in again.")
        if claims.get("type") != "access":
            raise unauthorized("TOKEN_INVALID", "Please log in again.")
        return claims

    # ---- refresh tokens -------------------------------------------------------------
    def refresh_expiry(self) -> datetime:
        return self.now() + self.refresh_ttl

    # ---- signed file tokens (local storage provider) ------------------------------
    def create_file_token(self, path: str, ttl_seconds: int) -> str:
        claims = {"type": "file", "path": path, "exp": int((self.now() + timedelta(seconds=ttl_seconds)).timestamp())}
        return jwt.encode(claims, self.secret, algorithm=self.ALGORITHM)

    def decode_file_token(self, token: str) -> str:
        try:
            claims = jwt.decode(token, self.secret, algorithms=[self.ALGORITHM])
        except jwt.PyJWTError:
            raise unauthorized("TOKEN_INVALID", "This link has expired.")
        if claims.get("type") != "file" or not isinstance(claims.get("path"), str):
            raise unauthorized("TOKEN_INVALID", "This link has expired.")
        return claims["path"]
