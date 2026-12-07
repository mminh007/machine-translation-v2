"""Application configuration loaded from environment variables."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    database_url: str = "sqlite+aiosqlite:///./.local_storage/langs_dev.db"
    redis_url: str = ""

    s3_endpoint: str = ""
    s3_bucket: str = "langs-audio"
    s3_access_key: str = "minioadmin"
    s3_secret_key: str = "minioadmin"
    local_audio_dir: str = ".local_storage/audio"

    jwt_secret_key: str = "change-me-in-production-min-32-chars-secret"
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 1440

    fastapi_host: str = "0.0.0.0"
    fastapi_port: int = 8000
    grpc_host: str = "0.0.0.0"
    grpc_port: int = 50051
    public_backend_url: str = "http://localhost:8000"

    ai_provider: str = "mock"
    vastai_vllm_base_url: str = "http://localhost:8001/v1"
    vastai_vllm_api_key: str = "EMPTY"
    vastai_model_name: str = "Qwen/Qwen2.5-14B-Instruct-AWQ"
    vastai_guardrail_url: str = ""
    vastai_tts_url: str = "http://localhost:8002/v1/audio/speech"

    def ensure_local_dirs(self) -> None:
        Path(self.local_audio_dir).mkdir(parents=True, exist_ok=True)
        if self.database_url.startswith("sqlite"):
            db_part = self.database_url.split("///", 1)[-1]
            if db_part and db_part != ":memory:":
                Path(db_part).parent.mkdir(parents=True, exist_ok=True)


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
