"""Configuração da aplicação via variáveis de ambiente (prefixo SHADOW_)."""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.constants import DEFAULT_SAMPLER, DEFAULT_SCHEDULER
from app.system_info import MemoryProfileName, read_host_memory, resolve_memory_profile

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

    # Perfil de memória: 'auto' (detecta RAM/VRAM), 'low' (6 GB VRAM / 8 GB RAM) ou 'balanced'.
    memory_profile: str = "auto"
    low_memory: bool | None = None

    # Limites de tempo e watchdog (segundos).
    generation_timeout_seconds: float = 360.0
    generation_stall_timeout_seconds: float = 180.0
    engine_poll_interval_seconds: float = 0.5
    engine_monitor_interval_seconds: float = 5.0
    engine_monitor_busy_interval_seconds: float = 10.0
    engine_health_timeout_seconds: float = 8.0
    engine_offline_threshold: int = 3
    engine_busy_grace_seconds: float = 25.0
    free_memory_after_heavy_job: bool = True

    # ---------------------------------------------------------------- Tempest-AI (busca web)
    tempest_url: str = "https://ai.buscar.app.br"
    tempest_api_key: str | None = None
    tempest_timeout_seconds: float = 20.0
    tempest_search_language: str = "en"
    tempest_use_llm: bool = True
    tempest_use_extract: bool = True
    tempest_llm_model: str = "default"

    thumbnail_size: int = 640
    thumbnail_quality: int = 88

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

    def active_memory_profile(self, *, vram_total_mb: int | None = None) -> MemoryProfileName:
        mem = read_host_memory()
        return resolve_memory_profile(
            self.memory_profile,
            low_memory_override=self.low_memory,
            ram_total_mb=mem.ram_total_mb,
            vram_total_mb=vram_total_mb,
        )

    def ensure_directories(self) -> None:
        for directory in (self.data_dir, self.images_dir, self.thumbnails_dir):
            directory.mkdir(parents=True, exist_ok=True)


@lru_cache
def get_settings() -> Settings:
    return Settings()
