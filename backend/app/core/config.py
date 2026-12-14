"""Application settings, read from environment variables (and an optional .env file).

No third-party settings library is used, so this module has no dependencies.
"""
from __future__ import annotations

import os
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

_TRUE = {"1", "true", "yes", "on"}


def _load_dotenv(path: Path) -> None:
    """Minimal .env loader: KEY=VALUE lines, # comments, no overriding of real env vars."""
    if not path.is_file():
        return
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        value = value.strip().strip('"').strip("'")
        os.environ.setdefault(key.strip(), value)


def _normalise_db_url(url: str) -> str:
    """Supabase gives postgres:// or postgresql:// URLs; SQLAlchemy needs the psycopg driver."""
    for prefix in ("postgres://", "postgresql://"):
        if url.startswith(prefix):
            return "postgresql+psycopg://" + url[len(prefix):]
    return url


@dataclass(frozen=True)
class Settings:
    app_env: str = "development"
    database_url: str = ""
    jwt_secret: str = "dev-only-change-me-dev-only-change-me"
    access_token_ttl_minutes: int = 15
    refresh_token_ttl_days: int = 7
    admin_origins: tuple[str, ...] = ("http://localhost:5000",)
    public_base_url: str = "http://localhost:8000"

    storage_provider: str = "local"  # local | supabase
    local_storage_dir: str = "./storage"
    supabase_url: str = ""
    supabase_service_key: str = ""
    supabase_bucket: str = "documents"
    signed_url_ttl_seconds: int = 300

    directions_provider: str = "fallback"  # google | osrm | fallback
    google_directions_api_key: str = ""
    osrm_url: str = "https://router.project-osrm.org"
    places_provider: str = "photon"  # photon | none
    photon_url: str = "https://photon.komoot.io"
    external_timeout_seconds: float = 5.0

    require_cnic_for_booking: bool = True
    max_document_bytes: int = 5 * 1024 * 1024
    log_level: str = "INFO"

    @property
    def is_production(self) -> bool:
        return self.app_env.lower() in {"production", "pilot"}

    @classmethod
    def from_env(cls) -> "Settings":
        _load_dotenv(Path(os.environ.get("ENV_FILE", ".env")))
        env = os.environ.get
        settings = cls(
            app_env=env("APP_ENV", "development"),
            database_url=_normalise_db_url(env("DATABASE_URL", "")),
            jwt_secret=env("JWT_SECRET", cls.jwt_secret),
            access_token_ttl_minutes=int(env("ACCESS_TOKEN_TTL_MINUTES", "15")),
            refresh_token_ttl_days=int(env("REFRESH_TOKEN_TTL_DAYS", "7")),
            admin_origins=tuple(o.strip() for o in env("ADMIN_ORIGIN", "http://localhost:5000").split(",") if o.strip()),
            public_base_url=env("PUBLIC_BASE_URL", "http://localhost:8000").rstrip("/"),
            storage_provider=env("STORAGE_PROVIDER", "local").lower(),
            local_storage_dir=env("LOCAL_STORAGE_DIR", "./storage"),
            supabase_url=env("SUPABASE_URL", "").rstrip("/"),
            supabase_service_key=env("SUPABASE_SERVICE_KEY", ""),
            supabase_bucket=env("SUPABASE_BUCKET", "documents"),
            signed_url_ttl_seconds=int(env("SIGNED_URL_TTL_SECONDS", "300")),
            directions_provider=env("DIRECTIONS_PROVIDER", "fallback").lower(),
            google_directions_api_key=env("GOOGLE_DIRECTIONS_API_KEY", ""),
            osrm_url=env("OSRM_URL", "https://router.project-osrm.org").rstrip("/"),
            places_provider=env("PLACES_PROVIDER", "photon").lower(),
            photon_url=env("PHOTON_URL", "https://photon.komoot.io").rstrip("/"),
            external_timeout_seconds=float(env("EXTERNAL_TIMEOUT_SECONDS", "5")),
            require_cnic_for_booking=env("REQUIRE_CNIC_FOR_BOOKING", "true").lower() in _TRUE,
            log_level=env("LOG_LEVEL", "INFO").upper(),
        )
        settings.validate()
        return settings

    def validate(self) -> None:
        if self.is_production:
            if self.jwt_secret == Settings.jwt_secret or len(self.jwt_secret) < 32:
                raise RuntimeError("JWT_SECRET must be set to a random value of at least 32 characters")
            if not self.database_url:
                raise RuntimeError("DATABASE_URL is required")
        if self.storage_provider == "supabase" and not (self.supabase_url and self.supabase_service_key):
            raise RuntimeError("SUPABASE_URL and SUPABASE_SERVICE_KEY are required for STORAGE_PROVIDER=supabase")
        if self.directions_provider == "google" and not self.google_directions_api_key:
            raise RuntimeError("GOOGLE_DIRECTIONS_API_KEY is required for DIRECTIONS_PROVIDER=google")


@lru_cache
def get_settings() -> Settings:
    return Settings.from_env()
