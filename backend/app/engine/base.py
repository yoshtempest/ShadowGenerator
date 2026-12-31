"""Contrato do motor de geração.

Qualquer backend de execução (ComfyUI, ou um fake nos testes) implementa ``Engine``.
A fila e a API dependem apenas desta interface, o que mantém o motor substituível.
"""

from __future__ import annotations

import asyncio
from abc import ABC, abstractmethod
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from typing import Any

from app.constants import (
    MAX_OUTPUT_DIMENSION,
    MAX_OUTPUT_PIXELS,
    VAE_TILE_OVERLAP,
    VAE_TILE_SIZE,
)


@dataclass(frozen=True)
class EngineHealth:
    online: bool
    url: str
    version: str | None = None
    device_name: str | None = None
    vram_total_mb: int | None = None
    vram_free_mb: int | None = None
    error: str | None = None
    checked_at: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass(frozen=True)
class LoraConfig:
    """LoRA aplicado em sequência ao checkpoint/CLIP."""

    name: str
    strength_model: float = 0.8
    strength_clip: float = 0.8


@dataclass(frozen=True)
class GenerationSpec:
    """Uma única imagem a ser gerada (a fila expande ``count`` em vários specs)."""

    generation_id: str
    image_index: int
    mode: str
    prompt: str
    negative_prompt: str
    model: str
    model_family: str
    width: int
    height: int
    steps: int
    cfg: float
    seed: int
    sampler: str
    scheduler: str
    # ---------------------------------------------------------------- qualidade / pós-processamento
    clip_skip: int = 1
    vae: str = "embedded"  # "embedded" ou nome do arquivo em models/vae
    loras: tuple[LoraConfig, ...] = ()
    hires_fix: bool = False
    hires_scale: float = 1.5
    hires_denoise: float = 0.38
    hires_steps: int = 12
    hires_mode: str = "auto"  # "auto" | "pixel" | "latent"
    detail_enhance: str = "off"  # "off" | "subtle" | "strong"
    upscale_factor: int = 0
    upscaler: str | None = None
    hires_upscaler: str | None = None
    # img2img / upscale sob demanda
    source_image_name: str | None = None
    denoise: float = 1.0
    refine: bool = False
    tiled_vae: bool = False
    vae_tile_size: int = VAE_TILE_SIZE
    vae_tile_overlap: int = VAE_TILE_OVERLAP
    max_output_dimension: int = MAX_OUTPUT_DIMENSION
    max_output_pixels: int = MAX_OUTPUT_PIXELS
    extra: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ImageResult:
    data: bytes
    seed: int
    prompt_id: str | None = None
    meta: dict[str, Any] = field(default_factory=dict)


ProgressCallback = Callable[[int, int], Awaitable[None] | None]
StageCallback = Callable[[str, str | None], Awaitable[None] | None]


class Engine(ABC):
    """Interface assíncrona do motor de geração."""

    @abstractmethod
    async def start(self) -> None:
        """Inicia recursos internos (conexões, listeners)."""

    @abstractmethod
    async def close(self) -> None:
        """Libera recursos internos."""

    @abstractmethod
    async def health(self) -> EngineHealth:
        """Retorna o estado atual do motor (nunca deve lançar exceção)."""

    @abstractmethod
    async def generate(
        self,
        spec: GenerationSpec,
        *,
        on_progress: ProgressCallback | None = None,
        on_stage: StageCallback | None = None,
        cancel_event: asyncio.Event | None = None,
    ) -> ImageResult:
        """Gera uma imagem. Deve lançar GenerationCancelledError se cancelada."""

    @abstractmethod
    async def interrupt(self) -> None:
        """Interrompe a geração em andamento, se houver."""

    async def free_memory(self) -> None:
        """Libera caches intermediários de memória no motor quando suportado."""
        return None

    async def upload_image(self, data: bytes, filename: str) -> str:
        """Envia uma imagem de entrada para o motor (img2img/upscale) e retorna o nome."""
        return filename


def is_cancelled(cancel_event: asyncio.Event | None) -> bool:
    return cancel_event is not None and cancel_event.is_set()
