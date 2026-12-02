"""Application settings, loaded from environment variables."""
from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_prefix="ROBIN_", env_file=".env", extra="ignore")

    app_name: str = "Robin Studio"
    version: str = "0.1.0"
    database_url: str = "postgresql://robin:robin@postgres:5432/robin"
    s3_endpoint_url: str = "http://minio:9000"
    s3_access_key: str = "minioadmin"
    s3_secret_key: str = "minioadmin"
    s3_bucket: str = "robin-vault"
    fonts_dir: str = "assets/fonts"
    cors_origins: str = "http://localhost:5173"


@lru_cache
def get_settings() -> Settings:
    return Settings()
