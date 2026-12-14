"""Application errors (SDD §19). Services raise these; the API layer renders the envelope."""
from __future__ import annotations

from dataclasses import dataclass


@dataclass
class FieldError:
    field: str
    message: str

    def as_dict(self) -> dict:
        return {"field": self.field, "message": self.message}


class AppError(Exception):
    def __init__(self, status_code: int, code: str, message: str, details: list[FieldError] | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.message = message
        self.details = details or []

    def envelope(self) -> dict:
        body: dict = {"code": self.code, "message": self.message}
        if self.details:
            body["details"] = [d.as_dict() for d in self.details]
        return {"error": body}

    def __repr__(self) -> str:  # helpful in test failures
        return f"AppError({self.status_code}, {self.code!r}, {self.message!r}, {self.details!r})"


# ---- factories --------------------------------------------------------------------------

def validation_error(details: list[FieldError], message: str = "Some fields are invalid.") -> AppError:
    return AppError(422, "VALIDATION_ERROR", message, details)


def field_error(field: str, message: str, code: str = "VALIDATION_ERROR") -> AppError:
    return AppError(422, code, message, [FieldError(field, message)])


def unauthorized(code: str = "TOKEN_INVALID", message: str = "Please log in again.") -> AppError:
    return AppError(401, code, message)


def forbidden(code: str = "FORBIDDEN", message: str = "You are not allowed to do this.") -> AppError:
    return AppError(403, code, message)


def not_found(message: str = "Not found.") -> AppError:
    return AppError(404, "NOT_FOUND", message)


def conflict(code: str, message: str) -> AppError:
    return AppError(409, code, message)


def file_too_large(field: str, limit_bytes: int) -> AppError:
    mb = limit_bytes // (1024 * 1024)
    return AppError(413, "FILE_TOO_LARGE", f"The file is larger than {mb} MB.", [FieldError(field, f"Maximum size is {mb} MB")])


def unsupported_file(field: str) -> AppError:
    return AppError(415, "UNSUPPORTED_FILE_TYPE", "Only JPEG or PNG images are accepted.",
                    [FieldError(field, "Must be a JPEG or PNG image")])


def maps_unavailable() -> AppError:
    return AppError(503, "MAPS_UNAVAILABLE", "The maps service is not responding. Please try again.")
