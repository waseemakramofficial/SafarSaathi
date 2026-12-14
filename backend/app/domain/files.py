"""Upload checks (FR-VER-04, SDD §18.4): size limit and file signature. The file name
extension and the declared content type are never trusted."""
from __future__ import annotations

from dataclasses import dataclass

from app.core.errors import file_too_large, unsupported_file

JPEG_MAGIC = b"\xff\xd8\xff"
PNG_MAGIC = b"\x89PNG\r\n\x1a\n"


@dataclass(frozen=True)
class Upload:
    field: str
    data: bytes
    filename: str | None = None


@dataclass(frozen=True)
class CheckedImage:
    data: bytes
    extension: str
    content_type: str


def sniff_image(data: bytes) -> tuple[str, str] | None:
    if data.startswith(JPEG_MAGIC):
        return "jpg", "image/jpeg"
    if data.startswith(PNG_MAGIC):
        return "png", "image/png"
    return None


def check_image(upload: Upload, max_bytes: int) -> CheckedImage:
    """413 when too large (checked first), 415 when not JPEG/PNG (includes empty files)."""
    if len(upload.data) > max_bytes:
        raise file_too_large(upload.field, max_bytes)
    kind = sniff_image(upload.data)
    if kind is None:
        raise unsupported_file(upload.field)
    return CheckedImage(upload.data, kind[0], kind[1])
