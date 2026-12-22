from functools import lru_cache
from typing import Literal
from urllib.parse import urlsplit
from uuid import UUID

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy.engine import make_url


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_name: str = "IoTSense API"
    app_env: str = "development"
    api_prefix: str = "/api/v1"
    database_url: str = Field(
        default="postgresql+psycopg://iotsense:iotsense@127.0.0.1:5433/iotsense"
    )
    log_level: str = "INFO"
    session_cookie_name: str = "iotsense_session"
    csrf_cookie_name: str = "iotsense_csrf"
    secure_cookies: bool = True
    session_ttl_hours: int = 12
    password_reset_ttl_minutes: int = 30
    login_rate_limit_attempts: int = Field(default=5, ge=1, le=100)
    login_rate_limit_window_seconds: int = Field(default=900, ge=1, le=86_400)
    rate_limit_store_url: str | None = None
    telemetry_max_clock_skew_seconds: int = 900
    telemetry_max_past_age_seconds: int = 86400
    telemetry_max_payload_bytes: int = 65536
    external_weather_enabled: bool = False
    external_environment_facility_id: UUID | None = None
    facility_latitude: float = Field(default=12.9716, ge=-90, le=90)
    facility_longitude: float = Field(default=77.5946, ge=-180, le=180)
    weather_refresh_seconds: int = Field(default=300, ge=60, le=86_400)
    weather_request_timeout_seconds: float = Field(default=8.0, gt=0, le=30)
    air_quality_refresh_seconds: int = Field(default=900, ge=300, le=86_400)
    hygiene_score_clean_min: int | None = None
    hygiene_score_moderate_min: int | None = None
    hygiene_score_bands_version: str | None = Field(default=None, max_length=48)
    hygiene_score_approved_by: str | None = Field(default=None, max_length=120)
    hygiene_score_engine: Literal["hygiene-v1", "paper-fusion-v1"] = "hygiene-v1"
    hygiene_score_stale_after_seconds: int = Field(default=300, ge=1, le=86_400)
    cors_origins: list[str] = Field(default_factory=list)
    allowed_hosts: list[str] = Field(default_factory=list)
    smtp_host: str | None = None
    smtp_port: int = 587
    smtp_username: str | None = None
    smtp_password: str | None = None
    smtp_from_email: str | None = None
    smtp_starttls: bool = True

    @model_validator(mode="after")
    def validate_hygiene_score_configuration(self) -> "Settings":
        band_values = (self.hygiene_score_clean_min, self.hygiene_score_moderate_min)
        if any(value is not None for value in band_values) and not all(
            value is not None for value in band_values
        ):
            raise ValueError("Both hygiene score band thresholds must be configured together.")
        if self.hygiene_score_bands_version and not all(value is not None for value in band_values):
            raise ValueError("Hygiene score band version requires both thresholds.")
        if all(value is not None for value in band_values):
            if not self.hygiene_score_bands_version or not self.hygiene_score_approved_by:
                raise ValueError("Configured hygiene score bands require a version and approver.")
            if not (0 <= self.hygiene_score_moderate_min <= self.hygiene_score_clean_min <= 100):
                raise ValueError("Hygiene score bands must satisfy 0 <= moderate <= clean <= 100.")
        if self.hygiene_score_stale_after_seconds < 1:
            raise ValueError("Hygiene score freshness window must be positive.")
        if self.app_env.casefold() == "production":
            if not self.secure_cookies:
                raise ValueError("Production requires secure session and CSRF cookies.")
            if not self.cors_origins or any(
                urlsplit(origin).scheme != "https"
                or not urlsplit(origin).netloc
                or urlsplit(origin).path not in {"", "/"}
                or "*" in origin
                for origin in self.cors_origins
            ):
                raise ValueError("Production CORS origins must be explicit HTTPS origins.")
            if not self.allowed_hosts or any(
                not host.strip() or host.strip() == "*" or "://" in host or "/" in host
                for host in self.allowed_hosts
            ):
                raise ValueError("Production requires explicit ALLOWED_HOSTS entries.")
            database = make_url(self.database_url)
            if (
                not database.drivername.startswith("postgresql")
                or not database.host
                or not database.username
                or not database.password
                or database.password == "iotsense"
            ):
                raise ValueError(
                    "Production requires PostgreSQL and non-example database credentials."
                )
            rate_limiter = urlsplit(self.rate_limit_store_url or "")
            if (
                rate_limiter.scheme != "rediss"
                or not rate_limiter.hostname
                or not rate_limiter.password
                or rate_limiter.hostname.casefold() in {"localhost", "127.0.0.1", "::1"}
            ):
                raise ValueError(
                    "Production requires an authenticated remote Redis TLS rate-limit store."
                )
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
