"""Private document storage (FR-VER-05, FR-VER-15, NFR-SEC-06).

* SupabaseStorage – private bucket, backend uses the service key, clients get signed URLs.
* LocalStorage    – development: files on disk, signed URLs served by GET /api/v1/files/{token}.
"""
from __future__ import annotations

import secrets
from pathlib import Path
from typing import Protocol
from urllib.parse import quote

from app.core.security import TokenManager
from app.domain.files import CheckedImage


class StorageError(Exception):
    pass


class StorageProvider(Protocol):
    def save_image(self, user_id: str, folder: str, image: CheckedImage) -> str: ...
    def signed_url(self, path: str | None) -> str | None: ...


def make_object_path(user_id: str, folder: str, extension: str) -> str:
    """{user_id}/{folder}/{random}.{ext} – random names, never guessable (SDD §9.4)."""
    return f"{user_id}/{folder}/{secrets.token_hex(16)}.{extension}"


class LocalStorage:
    def __init__(self, root: str, public_base_url: str, tokens: TokenManager, ttl_seconds: int = 300):
        self.root = Path(root).resolve()
        self.public_base_url = public_base_url.rstrip("/")
        self.tokens = tokens
        self.ttl_seconds = ttl_seconds

    def _full_path(self, path: str) -> Path:
        full = (self.root / path).resolve()
        if self.root not in full.parents:
            raise StorageError("Invalid storage path")
        return full

    def save_image(self, user_id: str, folder: str, image: CheckedImage) -> str:
        path = make_object_path(user_id, folder, image.extension)
        full = self._full_path(path)
        full.parent.mkdir(parents=True, exist_ok=True)
        full.write_bytes(image.data)
        return path

    def signed_url(self, path: str | None) -> str | None:
        if not path:
            return None
        token = self.tokens.create_file_token(path, self.ttl_seconds)
        return f"{self.public_base_url}/api/v1/files/{token}"

    def open(self, path: str) -> Path:
        full = self._full_path(path)
        if not full.is_file():
            raise StorageError("File not found")
        return full


class SupabaseStorage:
    def __init__(self, url: str, service_key: str, bucket: str, ttl_seconds: int = 300, timeout: float = 10.0):
        self.url = url.rstrip("/")
        self.service_key = service_key
        self.bucket = bucket
        self.ttl_seconds = ttl_seconds
        self.timeout = timeout

    def _headers(self, content_type: str | None = None) -> dict:
        headers = {"Authorization": f"Bearer {self.service_key}", "apikey": self.service_key}
        if content_type:
            headers["Content-Type"] = content_type
        return headers

    def save_image(self, user_id: str, folder: str, image: CheckedImage) -> str:
        import httpx

        path = make_object_path(user_id, folder, image.extension)
        endpoint = f"{self.url}/storage/v1/object/{self.bucket}/{quote(path)}"
        try:
            resp = httpx.post(endpoint, content=image.data, timeout=self.timeout,
                              headers={**self._headers(image.content_type), "x-upsert": "false"})
        except httpx.HTTPError as exc:
            raise StorageError(f"Upload failed: {exc.__class__.__name__}") from exc
        if resp.status_code >= 300:
            raise StorageError(f"Upload failed with HTTP {resp.status_code}")
        return path

    def signed_url(self, path: str | None) -> str | None:
        if not path:
            return None
        import httpx

        endpoint = f"{self.url}/storage/v1/object/sign/{self.bucket}/{quote(path)}"
        try:
            resp = httpx.post(endpoint, json={"expiresIn": self.ttl_seconds}, timeout=self.timeout,
                              headers=self._headers("application/json"))
            resp.raise_for_status()
            signed = resp.json().get("signedURL") or resp.json().get("signedUrl")
        except (httpx.HTTPError, ValueError) as exc:
            raise StorageError("Could not create a signed URL") from exc
        if not signed:
            raise StorageError("Could not create a signed URL")
        return signed if signed.startswith("http") else f"{self.url}/storage/v1{signed}"
