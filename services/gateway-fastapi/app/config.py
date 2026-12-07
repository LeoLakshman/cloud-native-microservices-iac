"""Configuration settings for the FastAPI gateway service."""

from __future__ import annotations

from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Environment-driven configuration for Redis caching, rate limiting, and downstream calls."""

    service_name: str = "gateway-fastapi"
    redis_url: str = "redis://localhost:6379/0"
    orders_service_url: str = "http://localhost:8080"
    cache_ttl_seconds: int = 60
    rate_limit_capacity: int = 30
    rate_limit_refill_per_sec: float = 5.0
    downstream_timeout_seconds: float = 3.0
    downstream_max_retries: int = 2

    @field_validator("orders_service_url", mode="before")
    @classmethod
    def ensure_http_scheme(cls, value: str) -> str:
        raw = str(value).strip()
        if raw and not raw.startswith(("http://", "https://")):
            return f"http://{raw}"
        return raw

    model_config = SettingsConfigDict(env_prefix="", case_sensitive=False)


settings = Settings()
