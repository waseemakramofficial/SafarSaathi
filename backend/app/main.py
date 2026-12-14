"""SafarSaathi API – FastAPI application (SDD §14.3, §17, §18.4, §19).

Run:  uvicorn app.main:app --reload
Docs: http://localhost:8000/docs   (OpenAPI JSON at /api/v1/openapi.json)
"""
from __future__ import annotations

import json
import logging
import time
import uuid

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.config import get_settings
from app.core.errors import AppError
from app.routers import account, admin, auth, driver, places, rides, system, users, verification

API_PREFIX = "/api/v1"
log = logging.getLogger("safarsaathi")


def _error(status: int, code: str, message: str, details: list | None = None) -> JSONResponse:
    body: dict = {"code": code, "message": message}
    if details:
        body["details"] = details
    return JSONResponse({"error": body}, status_code=status)


def _field_name(loc: tuple) -> str:
    parts = [str(p) for p in loc if p not in ("body", "query", "path", "form")]
    return ".".join(parts) or "body"


def create_app() -> FastAPI:
    settings = get_settings()
    logging.basicConfig(level=settings.log_level, format="%(message)s")

    app = FastAPI(
        title="SafarSaathi API",
        version="1.0.0-increment1",
        description="Phase 1, increment 1: auth, profile, roles, verification, admin review, fare estimate.",
        openapi_url=f"{API_PREFIX}/openapi.json",
        docs_url="/docs",
        redoc_url=None,
    )

    # ---- CORS: only the admin dashboard origin (NFR-SEC-09) -----------------------
    app.add_middleware(
        CORSMiddleware,
        allow_origins=list(settings.admin_origins),
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type"],
        allow_credentials=False,
    )

    # ---- request id, structured log, security headers (NFR-OBS-01, §18.4) -------
    @app.middleware("http")
    async def request_context(request: Request, call_next):
        request_id = request.headers.get("X-Request-ID") or uuid.uuid4().hex
        started = time.perf_counter()
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        if settings.is_production:
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"
        log.info(json.dumps({
            "request_id": request_id,
            "user_id": getattr(request.state, "user_id", None),
            "method": request.method,
            "path": request.url.path,  # never the query string or body (no tokens/CNIC in logs)
            "status": response.status_code,
            "latency_ms": round((time.perf_counter() - started) * 1000, 1),
        }))
        return response

    # ---- error envelope (§17.1, §19.3) -------------------------------------------
    @app.exception_handler(AppError)
    async def app_error(_: Request, exc: AppError):
        return JSONResponse(exc.envelope(), status_code=exc.status_code)

    @app.exception_handler(RequestValidationError)
    async def validation_error(_: Request, exc: RequestValidationError):
        errors = exc.errors()
        if any(e.get("type") == "json_invalid" for e in errors):
            return _error(400, "BAD_REQUEST", "The request body is not valid JSON.")
        details = [{"field": _field_name(tuple(e.get("loc", ()))), "message": e.get("msg", "Invalid value")}
                   for e in errors]
        return _error(422, "VALIDATION_ERROR", "Some fields are invalid.", details)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(_: Request, exc: StarletteHTTPException):
        codes = {404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED", 401: "TOKEN_INVALID", 403: "FORBIDDEN"}
        message = exc.detail if isinstance(exc.detail, str) else "Request failed."
        return _error(exc.status_code, codes.get(exc.status_code, "BAD_REQUEST"), message)

    try:  # a unique-constraint race that slipped past the service checks → 409, not 500
        from sqlalchemy.exc import IntegrityError

        @app.exception_handler(IntegrityError)
        async def integrity_error(_: Request, exc: IntegrityError):
            return _error(409, "DUPLICATE_RESOURCE", "This record conflicts with an existing one.")
    except ImportError:  # pragma: no cover
        pass

    @app.exception_handler(Exception)
    async def unexpected(request: Request, exc: Exception):
        log.exception("unhandled error on %s %s", request.method, request.url.path)
        return _error(500, "INTERNAL_ERROR", "Something went wrong. Please try again.")

    for module in (auth, account, users, verification, places, rides, driver, admin, system):
        app.include_router(module.router, prefix=API_PREFIX)
    return app


app = create_app()
