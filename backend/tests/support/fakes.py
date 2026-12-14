"""Test doubles for external services."""
from __future__ import annotations

import hashlib
import hmac
import os

from app.domain.files import CheckedImage, Upload
from app.integrations.directions import DirectionsUnavailable, NoRouteFound, Route
from app.integrations.storage import make_object_path

JPEG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64


def jpeg(field: str, size: int | None = None) -> Upload:
    data = JPEG if size is None else JPEG + b"\x00" * (size - len(JPEG))
    return Upload(field=field, data=data, filename="photo.jpg")


def png(field: str) -> Upload:
    return Upload(field=field, data=PNG, filename="photo.png")


class FastHasher:
    """Salted PBKDF2 – stands in for bcrypt in tests (bcrypt is checked separately)."""

    def hash(self, password: str) -> str:
        salt = os.urandom(8).hex()
        digest = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 1000).hex()
        return f"pbkdf2${salt}${digest}"

    def verify(self, password: str, password_hash: str) -> bool:
        try:
            _, salt, digest = password_hash.split("$")
        except ValueError:
            return False
        check = hashlib.pbkdf2_hmac("sha256", password.encode(), salt.encode(), 1000).hex()
        return hmac.compare_digest(check, digest)


class FakeStorage:
    def __init__(self):
        self.files: dict[str, CheckedImage] = {}
        self.fail = False

    def save_image(self, user_id: str, folder: str, image: CheckedImage) -> str:
        if self.fail:
            from app.integrations.storage import StorageError
            raise StorageError("down")
        path = make_object_path(user_id, folder, image.extension)
        self.files[path] = image
        return path

    def signed_url(self, path):
        return None if not path else f"https://signed.example/{path}?token=t&expires=300"


class FakeDirections:
    """Returns the SDD's illustrative route (8.2 km, 21 min) unless told to fail."""

    def __init__(self, distance=8200, duration=1260, mode="ok"):
        self.distance, self.duration, self.mode = distance, duration, mode
        self.calls = 0

    def route(self, origin, destination):
        self.calls += 1
        if self.mode == "down":
            raise DirectionsUnavailable("timeout")
        if self.mode == "none":
            raise NoRouteFound("ZERO_RESULTS")
        return Route("_p~iF~ps|U_ulLnnqC", self.distance, self.duration)
