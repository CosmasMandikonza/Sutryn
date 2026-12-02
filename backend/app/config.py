from __future__ import annotations

from functools import lru_cache
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Server
    host: str = "0.0.0.0"
    port: int = 8000

    # Database
    database_url: str = "sqlite:///./sutryn.db"

    # Media storage
    media_storage_backend: Literal["local"] = "local"
    media_local_dir: str = "./media"
    max_upload_bytes: int = 2 * 1024 * 1024 * 1024  # 2 GB

    # Allowed video MIME types
    allowed_video_mime_types: str = "video/mp4,video/webm,video/quicktime,video/x-msvideo"

    # CORS
    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"

    # Future integrations (not used in Milestone 1)
    videodb_api_key: str = ""
    gemini_api_key: str = ""

    @property
    def allowed_mime_types_set(self) -> set[str]:
        return {m.strip() for m in self.allowed_video_mime_types.split(",")}

    @property
    def cors_origins_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",")]


@lru_cache
def get_settings() -> Settings:
    return Settings()
