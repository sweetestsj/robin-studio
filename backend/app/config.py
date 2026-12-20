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
    cors_origins: str = "http://localhost:6377"
    access_code: str = ""
    git_sha: str = ""

    # M1 Vault Worker settings
    drive_inbox_folder_id: str = ""
    google_service_account_json: str = ""
    gemini_api_key: str = ""
    gemini_vision_model: str = "gemini-3.1-flash-lite"
    gemini_script_model: str = "gemini-3.5-flash"
    gemini_image_model: str = "gemini-3-pro-image"
    gemini_embedding_model: str = "gemini-embedding-001"
    worker_max_image_dim: int = 1600
    worker_burst_window_seconds: int = 90
    worker_video_thumb_retries: int = 3
    worker_video_thumb_retry_delay: float = 5.0


@lru_cache
def get_settings() -> Settings:
    return Settings()
