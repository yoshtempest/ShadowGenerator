"""Configuração da aplicação via variáveis de ambiente (prefixo SHADOW_)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.constants import DEFAULT_SAMPLER, DEFAULT_SCHEDULER

PROJECT_ROOT = Path(__file__).resolve().parents[2]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="SHADOW_",
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "ShadowGenerator"
    version: str = "0.1.0"

    host: str = "127.0.0.1"
    port: int = 8000

    data_dir: Path = Field(default=PROJECT_ROOT / "data")
    comfyui_url: str = "http://127.0.0.1:8188"
    comfyui_dir: Path = Field(default=PROJECT_ROOT / "engine" / "ComfyUI")
    models_dir: Path | None = None
    default_model: str | None = None

    default_sampler: str = DEFAULT_SAMPLER
    default_scheduler: str = DEFAULT_SCHEDULER

    generation_timeout_seconds: float = 600.0
    engine_poll_interval_seconds: float = 0.4
    engine_monitor_interval_seconds: float = 5.0
    engine_health_timeout_seconds: float = 2.0

    thumbnail_size: int = 512
    thumbnail_quality: int = 82

    static_dir: Path = Field(default=PROJECT_ROOT / "frontend" / "dist")
    cors_origins: list[str] = Field(
        default_factory=lambda: ["http://127.0.0.1:5173", "http://localhost:5173"]
    )

    @property
    def resolved_models_dir(self) -> Path:
        if self.models_dir is not None:
            return self.models_dir
        return self.comfyui_dir / "models" / "checkpoints"

    @property
    def images_dir(self) -> Path:
        return self.data_dir / "images"

    @property
    def thumbnails_dir(self) -> Path:
        return self.data_dir / "thumbnails"

    @property
    def database_url(self) -> str:
        db_path = (self.data_dir / "shadow.db").as_posix()
        return f"sqlite+aiosqlite:///{db_path}"

    def ensure_directories(self) -> None:
        for directory in (self.data_dir, self.images_dir, self.thumbnails_dir):
            directory.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    return Settings()
