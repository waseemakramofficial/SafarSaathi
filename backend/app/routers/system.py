"""Endpoint 38 (health) and the local-storage signed file URL."""
import mimetypes

from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse, JSONResponse

from app.core.deps import get_storage, get_token_manager
from app.core.errors import not_found
from app.core.security import TokenManager
from app.integrations.storage import LocalStorage, StorageError, StorageProvider

router = APIRouter(tags=["System"])


def get_db_check() -> bool:
    from app.repositories.sql.database import database_ok

    return database_ok()


@router.get("/health", summary="Service health check")
def health(db: bool = Depends(get_db_check)):
    from app.core.config import get_settings

    s = get_settings()
    body = {"data": {"status": "ok" if db else "degraded", "database": "ok" if db else "unavailable",
                     "directions": s.directions_provider, "places": s.places_provider,
                     "version": "1.0.0-increment1"}}
    return JSONResponse(body, status_code=200 if db else 503)


@router.get("/files/{token}", include_in_schema=False)
def signed_file(token: str, storage: StorageProvider = Depends(get_storage),
                tokens: TokenManager = Depends(get_token_manager)):
    """Development only (STORAGE_PROVIDER=local). The short-lived token is the credential."""
    if not isinstance(storage, LocalStorage):
        raise not_found()
    path = tokens.decode_file_token(token)
    try:
        full = storage.open(path)
    except StorageError:
        raise not_found("File not found.")
    media_type = mimetypes.guess_type(full.name)[0] or "application/octet-stream"
    return FileResponse(full, media_type=media_type, headers={"Cache-Control": "private, max-age=60"})
