"""Schemas Pydantic de entrada e saída da API."""

from __future__ import annotations

import math
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.constants import (
    DEFAULT_CFG,
    DEFAULT_COUNT,
    DEFAULT_HEIGHT,
    DEFAULT_STEPS,
    DEFAULT_WIDTH,
    DIMENSION_STEP,
    MAX_CFG,
    MAX_DIMENSION,
    MAX_IMAGES_PER_JOB,
    MAX_NEGATIVE_PROMPT_LENGTH,
    MAX_PIXELS,
    MAX_PROMPT_LENGTH,
    MAX_SEED,
    MAX_STEPS,
    MIN_CFG,
    MIN_DIMENSION,
    MIN_SEED,
    MIN_STEPS,
    RANDOM_SEED,
    SUPPORTED_MODES,
)
from app.db_models import Generation, Image
from app.domain import GenerationStatus


class GenerationRequest(BaseModel):
    """Parâmetros de uma solicitação de geração (txt2img na v1)."""

    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "examples": [
                {
                    "prompt": (
                        "Crie um guerreiro medieval utilizando uma armadura dourada, "
                        "segurando uma espada flamejante, em um cenário sombrio."
                    ),
                    "negative_prompt": "baixa qualidade, borrado, deformado",
                    "width": 512,
                    "height": 512,
                    "count": 1,
                    "seed": -1,
                    "steps": 25,
                    "cfg": 7.0,
                }
            ]
        },
    )

    prompt: str = Field(description="Descrição da imagem desejada.")
    negative_prompt: str = Field(
        default="", description="Descrição do que deve ser evitado na imagem."
    )
    model: str | None = Field(
        default=None,
        description="Nome do checkpoint. Se omitido, usa o modelo padrão disponível.",
    )
    width: int = Field(default=DEFAULT_WIDTH, description="Largura em pixels (múltipla de 8).")
    height: int = Field(default=DEFAULT_HEIGHT, description="Altura em pixels (múltipla de 8).")
    count: int = Field(default=DEFAULT_COUNT, description="Quantidade de imagens (1 a 4).")
    seed: int = Field(
        default=RANDOM_SEED, description="Seed base; -1 para escolher uma seed aleatória."
    )
    steps: int = Field(default=DEFAULT_STEPS, description="Número de etapas de amostragem.")
    cfg: float = Field(default=DEFAULT_CFG, description="Escala de orientação (CFG).")
    mode: str = Field(default="txt2img", description="Modo de geração.")

    @field_validator("prompt")
    @classmethod
    def _validate_prompt(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("O prompt não pode estar vazio.")
        if len(value) > MAX_PROMPT_LENGTH:
            raise ValueError(f"O prompt deve ter no máximo {MAX_PROMPT_LENGTH} caracteres.")
        return value

    @field_validator("negative_prompt")
    @classmethod
    def _validate_negative_prompt(cls, value: str) -> str:
        value = value.strip()
        if len(value) > MAX_NEGATIVE_PROMPT_LENGTH:
            raise ValueError(
                f"O negative prompt deve ter no máximo {MAX_NEGATIVE_PROMPT_LENGTH} caracteres."
            )
        return value

    @field_validator("model")
    @classmethod
    def _validate_model(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            return None
        if len(value) > 255:
            raise ValueError("O nome do modelo é muito longo.")
        return value

    @field_validator("mode")
    @classmethod
    def _validate_mode(cls, value: str) -> str:
        if value not in SUPPORTED_MODES:
            raise ValueError("Modo de geração não suportado nesta versão.")
        return value

    @field_validator("width")
    @classmethod
    def _validate_width(cls, value: int) -> int:
        return _validate_dimension(value, "A largura")

    @field_validator("height")
    @classmethod
    def _validate_height(cls, value: int) -> int:
        return _validate_dimension(value, "A altura")

    @field_validator("count")
    @classmethod
    def _validate_count(cls, value: int) -> int:
        if not 1 <= value <= MAX_IMAGES_PER_JOB:
            raise ValueError(f"A quantidade de imagens deve estar entre 1 e {MAX_IMAGES_PER_JOB}.")
        return value

    @field_validator("seed")
    @classmethod
    def _validate_seed(cls, value: int) -> int:
        if value != RANDOM_SEED and not MIN_SEED <= value <= MAX_SEED:
            raise ValueError(
                f"A seed deve ser -1 (aleatória) ou estar entre {MIN_SEED} e {MAX_SEED}."
            )
        return value

    @field_validator("steps")
    @classmethod
    def _validate_steps(cls, value: int) -> int:
        if not MIN_STEPS <= value <= MAX_STEPS:
            raise ValueError(f"Os steps devem estar entre {MIN_STEPS} e {MAX_STEPS}.")
        return value

    @field_validator("cfg")
    @classmethod
    def _validate_cfg(cls, value: float) -> float:
        if not math.isfinite(value) or not MIN_CFG <= value <= MAX_CFG:
            raise ValueError(f"O CFG deve estar entre {MIN_CFG:g} e {MAX_CFG:g}.")
        return round(float(value), 2)

    @model_validator(mode="after")
    def _validate_pixels(self) -> GenerationRequest:
        if self.width * self.height > MAX_PIXELS:
            max_pixels = f"{MAX_PIXELS:,}".replace(",", ".")
            raise ValueError(
                f"A resolução máxima é de {max_pixels} pixels (por exemplo, 1024 × 1024)."
            )
        return self


def _validate_dimension(value: int, label: str) -> int:
    if not MIN_DIMENSION <= value <= MAX_DIMENSION:
        raise ValueError(f"{label} deve estar entre {MIN_DIMENSION} e {MAX_DIMENSION} pixels.")
    if value % DIMENSION_STEP != 0:
        raise ValueError(f"{label} deve ser múltipla de {DIMENSION_STEP} pixels.")
    return value


class ImageOut(BaseModel):
    id: str
    generation_id: str
    position: int
    seed: int
    width: int
    height: int
    file_size: int
    created_at: datetime
    prompt: str
    negative_prompt: str
    model: str
    mode: str
    steps: int
    cfg: float
    sampler: str
    scheduler: str
    url: str
    thumbnail_url: str
    download_url: str

    @classmethod
    def from_db(cls, image: Image, generation: Generation | None = None) -> ImageOut:
        gen = generation or image.generation
        return cls(
            id=image.id,
            generation_id=image.generation_id,
            position=image.position,
            seed=image.seed,
            width=image.width,
            height=image.height,
            file_size=image.file_size,
            created_at=image.created_at,
            prompt=gen.prompt,
            negative_prompt=gen.negative_prompt,
            model=gen.model,
            mode=gen.mode,
            steps=gen.steps,
            cfg=gen.cfg,
            sampler=gen.sampler,
            scheduler=gen.scheduler,
            url=f"/api/images/{image.id}/file",
            thumbnail_url=(
                f"/api/images/{image.id}/thumbnail"
                if image.thumbnail_filename
                else f"/api/images/{image.id}/file"
            ),
            download_url=f"/api/images/{image.id}/download",
        )


class GenerationOut(BaseModel):
    id: str
    status: GenerationStatus
    mode: str
    prompt: str
    negative_prompt: str
    model: str
    width: int
    height: int
    count: int
    seed: int
    steps: int
    cfg: float
    sampler: str
    scheduler: str
    progress: float
    current_step: int
    total_steps: int
    current_image: int
    queue_position: int | None = None
    error: str | None = None
    created_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None
    images: list[ImageOut] = Field(default_factory=list)

    @classmethod
    def from_db(cls, generation: Generation, queue_position: int | None = None) -> GenerationOut:
        images = [
            ImageOut.from_db(image, generation)
            for image in sorted(generation.images, key=lambda item: item.position)
        ]
        return cls(
            id=generation.id,
            status=generation.status,
            mode=generation.mode,
            prompt=generation.prompt,
            negative_prompt=generation.negative_prompt,
            model=generation.model,
            width=generation.width,
            height=generation.height,
            count=generation.count,
            seed=generation.seed,
            steps=generation.steps,
            cfg=generation.cfg,
            sampler=generation.sampler,
            scheduler=generation.scheduler,
            progress=generation.progress,
            current_step=generation.current_step,
            total_steps=generation.total_steps,
            current_image=generation.current_image,
            queue_position=queue_position,
            error=generation.error,
            created_at=generation.created_at,
            started_at=generation.started_at,
            completed_at=generation.completed_at,
            images=images,
        )


class GenerationListOut(BaseModel):
    items: list[GenerationOut]
    total: int
    limit: int
    offset: int


class ImageListOut(BaseModel):
    items: list[ImageOut]
    total: int
    limit: int
    offset: int


class ModelInfoOut(BaseModel):
    name: str
    display_name: str
    family: str
    supported: bool
    reason: str | None = None
    size_bytes: int = 0
    is_default: bool = False


class ModelListOut(BaseModel):
    models: list[ModelInfoOut]
    default_model: str | None
    models_dir: str
    supported_families: list[str]


class EngineStatusOut(BaseModel):
    online: bool
    url: str
    version: str | None = None
    device_name: str | None = None
    vram_total_mb: int | None = None
    vram_free_mb: int | None = None
    error: str | None = None
    checked_at: datetime


class QueueStatsOut(BaseModel):
    queued: int
    running: int


class HealthResponse(BaseModel):
    status: str = "ok"
    name: str
    version: str
    engine: EngineStatusOut
    queue: QueueStatsOut


class ErrorResponse(BaseModel):
    detail: Any
