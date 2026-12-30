from decimal import Decimal

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    database_url: str = "postgresql://postgres:postgres@localhost:5432/medmatch"
    gemini_api_key: str | None = None
    gemini_model: str = "gemini-3.5-flash-lite"
    gemini_timeout_seconds: float = Field(default=120.0, gt=0, le=240)
    cors_origins: str = "http://localhost:3000"
    default_vendor_scope: str = "unassigned"
    max_upload_bytes: int = Field(default=10_000_000, gt=0)
    storage_backend: str = "local"
    local_storage_dir: str = "private-storage"
    s3_endpoint_url: str | None = None
    s3_bucket: str | None = None
    s3_access_key_id: str | None = None
    s3_secret_access_key: str | None = None
    s3_region: str = "auto"
    # Calls to endpoints that use Gemini. 0 turns a limit off.
    rate_limit_per_hour: int = Field(default=30, ge=0)
    rate_limit_per_day: int = Field(default=200, ge=0)
    worker_concurrency: int = Field(default=4, ge=1, le=8)
    worker_poll_interval_seconds: float = Field(default=1.0, gt=0)
    worker_max_attempts: int = Field(default=5, ge=1, le=20)
    worker_retry_base_seconds: float = Field(default=2.0, gt=0)
    worker_retry_max_seconds: float = Field(default=120.0, gt=0)
    low_ocr_confidence_threshold: float = Field(default=0.65, ge=0, le=1)
    invoice_total_tolerance: Decimal = Field(default=Decimal("1.00"), ge=0)

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    @property
    def cors_origin_list(self) -> list[str]:
        return [
            origin.strip() for origin in self.cors_origins.split(",") if origin.strip()
        ]
