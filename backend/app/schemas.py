"""Schemas Pydantic de entrada e saída da API."""

from __future__ import annotations

import math
from collections.abc import Callable
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.constants import (
    AUTO_VAE,
    DEFAULT_CFG,
    DEFAULT_CLIP_SKIP,
    DEFAULT_COUNT,
    DEFAULT_DETAIL_ENHANCE,
    DEFAULT_HEIGHT,
    DEFAULT_HIRES_DENOISE,
    DEFAULT_HIRES_FIX,
    DEFAULT_HIRES_MODE,
    DEFAULT_HIRES_SCALE,
    DEFAULT_HIRES_STEPS,
    DEFAULT_IMG2IMG_DENOISE,
    DEFAULT_LORA_STRENGTH,
    DEFAULT_SAMPLER,
    DEFAULT_SCHEDULER,
    DEFAULT_STEPS,
    DEFAULT_UPSCALE_FACTOR,
    DEFAULT_WIDTH,
    DIMENSION_STEP,
    EMBEDDED_VAE,
    MAX_CFG,
    MAX_CHAT_MESSAGE_LENGTH,
    MAX_CHAT_TITLE_LENGTH,
    MAX_CLIP_SKIP,
    MAX_DIFFUSION_DIMENSION,
    MAX_DIFFUSION_PIXELS,
    MAX_DIMENSION,
    MAX_HIRES_DENOISE,
    MAX_HIRES_SCALE,
    MAX_IMAGES_PER_JOB,
    MAX_IMG2IMG_DENOISE,
    MAX_LORA_STRENGTH,
    MAX_LORAS_PER_JOB,
    MAX_NEGATIVE_PROMPT_LENGTH,
    MAX_PIXELS,
    MAX_PROMPT_LENGTH,
    MAX_SEED,
    MAX_STEPS,
    MAX_TOTAL_STEPS,
    MIN_CFG,
    MIN_CLIP_SKIP,
    MIN_DIMENSION,
    MIN_HIRES_DENOISE,
    MIN_HIRES_SCALE,
    MIN_IMG2IMG_DENOISE,
    MIN_SEED,
    MIN_STEPS,
    RANDOM_SEED,
    SUPPORTED_DETAIL_ENHANCE,
    SUPPORTED_HIRES_MODES,
    SUPPORTED_MODES,
    SUPPORTED_SAMPLERS,
    SUPPORTED_SCHEDULERS,
    UPSCALE_FACTORS,
)
from app.db_models import ChatMessage, Conversation, Generation, Image
from app.domain import GenerationStage, GenerationStatus, stage_label
from app.quality import (
    ProfileLimits,
    compute_render_plan,
    diffusion_exceeds_limit,
    format_megapixels,
)
from app.styles import STYLE_PRESETS


class LoraRequest(BaseModel):
    """LoRA aplicado em sequência ao checkpoint (até 3 por geração)."""

    model_config = ConfigDict(extra="forbid")

    name: str = Field(description="Nome do arquivo na pasta models/loras.")
    strength_model: float = Field(
        default=DEFAULT_LORA_STRENGTH, description="Força no modelo de difusão (0 a 1,5)."
    )
    strength_clip: float = Field(
        default=DEFAULT_LORA_STRENGTH, description="Força no codificador de texto (0 a 1,5)."
    )

    @field_validator("name")
    @classmethod
    def _validate_name(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("O nome do LoRA não pode estar vazio.")
        if len(value) > 255:
            raise ValueError("O nome do LoRA é muito longo.")
        return value

    @field_validator("strength_model", "strength_clip")
    @classmethod
    def _validate_strength(cls, value: float) -> float:
        if not math.isfinite(value) or not 0.0 <= value <= MAX_LORA_STRENGTH:
            raise ValueError(f"A força do LoRA deve estar entre 0 e {MAX_LORA_STRENGTH:g}.")
        return round(float(value), 2)


class GenerationRequest(BaseModel):
    """Parâmetros de uma solicitação de geração (txt2img com extras opcionais)."""

    model_config = ConfigDict(
        extra="forbid",
        json_schema_extra={
            "examples": [
                {
                    "prompt": (
                        "medieval warrior wearing ornate golden armor, holding a flaming sword, "
                        "dark atmospheric background, dramatic cinematic lighting, volumetric fog, "
                        "highly detailed, sharp focus, fantasy concept art, epic composition"
                    ),
                    "negative_prompt": (
                        "low quality, worst quality, lowres, blurry, deformed, disfigured, "
                        "bad anatomy, bad hands, extra fingers, watermark, text"
                    ),
                    "model": "DreamShaper_8_pruned.safetensors",
                    "width": 512,
                    "height": 512,
                    "count": 1,
                    "seed": -1,
                    "steps": 20,
                    "cfg": 7.0,
                    "sampler": "dpmpp_2m",
                    "scheduler": "karras",
                    "style": "fantasy",
                    "clip_skip": 1,
                    "hires_fix": True,
                    "hires_scale": 1.5,
                    "hires_denoise": 0.45,
                    "hires_steps": 12,
                    "upscale_factor": 0,
                }
            ]
        },
    )

    prompt: str = Field(description="Descrição da imagem desejada (idealmente em inglês).")
    negative_prompt: str = Field(
        default="", description="Descrição do que deve ser evitado na imagem."
    )
    model: str | None = Field(
        default=None,
        description="Nome do checkpoint. Se omitido, usa o modelo padrão disponível.",
    )
    width: int = Field(default=DEFAULT_WIDTH, description="Largura base em pixels (múltipla de 8).")
    height: int = Field(
        default=DEFAULT_HEIGHT, description="Altura base em pixels (múltipla de 8)."
    )
    count: int = Field(default=DEFAULT_COUNT, description="Quantidade de imagens (1 a 4).")
    seed: int = Field(
        default=RANDOM_SEED, description="Seed base; -1 para escolher uma seed aleatória."
    )
    steps: int = Field(default=DEFAULT_STEPS, description="Número de etapas da primeira passada.")
    cfg: float = Field(default=DEFAULT_CFG, description="Escala de orientação (CFG).")
    mode: str = Field(default="txt2img", description="Modo de geração.")

    # ---------------------------------------------------------------- amostragem e texto
    sampler: str = Field(default=DEFAULT_SAMPLER, description="Amostrador do ComfyUI.")
    scheduler: str = Field(default=DEFAULT_SCHEDULER, description="Agendador do ComfyUI.")
    clip_skip: int = Field(
        default=DEFAULT_CLIP_SKIP, description="Camadas finais do CLIP ignoradas (1 a 4)."
    )
    style: str = Field(
        default="none",
        description="Preset de estilo aplicado ao prompt/negativo na pasta de estilos.",
    )

    # ---------------------------------------------------------------- pós-processamento
    vae: str = Field(
        default=AUTO_VAE,
        description="'auto', 'embedded' ou o nome de um arquivo em models/vae.",
    )
    hires_fix: bool = Field(default=DEFAULT_HIRES_FIX, description="Ativa a segunda passada.")
    hires_scale: float = Field(
        default=DEFAULT_HIRES_SCALE, description="Fator de ampliação latente (1,2 a 2,0)."
    )
    hires_denoise: float = Field(
        default=DEFAULT_HIRES_DENOISE, description="Denoise da segunda passada (0,2 a 0,8)."
    )
    hires_steps: int = Field(
        default=DEFAULT_HIRES_STEPS, description="Passos da segunda passada."
    )
    hires_mode: str = Field(
        default=DEFAULT_HIRES_MODE,
        description="Modo do Hires fix: 'auto' (pixel-space com upscaler), 'pixel' ou 'latent'.",
    )
    detail_enhance: str = Field(
        default=DEFAULT_DETAIL_ENHANCE,
        description="Realce de detalhes: 'off', 'subtle' (FreeU+RescaleCFG) ou 'strong' (+PAG).",
    )
    sharpen: bool = Field(
        default=False,
        description="Aplica Unsharp Mask muito sutil pós-geração para compensar reamostragem.",
    )
    web_search: bool = Field(
        default=False,
        description=(
            "Quando true, pesquisa o assunto na web via Tempest-AI antes da geração "
            "para enriquecer o prompt com detalhes visuais reais."
        ),
    )
    source_image_id: str | None = Field(
        default=None,
        description="ID de imagem existente usada como base quando mode='img2img'.",
    )
    denoise: float = Field(
        default=DEFAULT_IMG2IMG_DENOISE,
        description="Força de alteração no modo img2img (0,15 a 0,9).",
    )
    upscale_factor: int = Field(
        default=DEFAULT_UPSCALE_FACTOR, description="Upscale opcional com modelo (0, 2 ou 4)."
    )
    upscaler: str | None = Field(
        default=None,
        description="Nome do modelo em models/upscale_models; se omitido, usa o recomendado.",
    )
    loras: list[LoraRequest] = Field(
        default_factory=list, description="LoRAs aplicados em sequência (0 a 3)."
    )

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
        if value not in SUPPORTED_MODES or value == "upscale":
            raise ValueError(
                "Modo de geração não suportado nesta rota. Use 'txt2img' ou 'img2img'."
            )
        return value

    @field_validator("hires_mode")
    @classmethod
    def _validate_hires_mode(cls, value: str) -> str:
        normalized = (value or DEFAULT_HIRES_MODE).strip().lower()
        if normalized not in SUPPORTED_HIRES_MODES:
            allowed = ", ".join(SUPPORTED_HIRES_MODES)
            raise ValueError(f"Modo do Hires fix inválido. Use: {allowed}.")
        return normalized

    @field_validator("detail_enhance")
    @classmethod
    def _validate_detail_enhance(cls, value: str) -> str:
        normalized = (value or DEFAULT_DETAIL_ENHANCE).strip().lower()
        if normalized not in SUPPORTED_DETAIL_ENHANCE:
            allowed = ", ".join(SUPPORTED_DETAIL_ENHANCE)
            raise ValueError(f"Realce de detalhes inválido. Use: {allowed}.")
        return normalized

    @field_validator("denoise")
    @classmethod
    def _validate_denoise(cls, value: float) -> float:
        if not math.isfinite(value) or not MIN_IMG2IMG_DENOISE <= value <= MAX_IMG2IMG_DENOISE:
            raise ValueError(
                f"O denoise do img2img deve estar entre {MIN_IMG2IMG_DENOISE:g} e "
                f"{MAX_IMG2IMG_DENOISE:g}."
            )
        return round(float(value), 2)

    @field_validator("source_image_id")
    @classmethod
    def _validate_source_image_id(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = value.strip()
        if not cleaned:
            return None
        if len(cleaned) > 64:
            raise ValueError("ID da imagem de origem inválido.")
        return cleaned

    @field_validator("sampler")
    @classmethod
    def _validate_sampler(cls, value: str) -> str:
        value = value.strip()
        if value not in SUPPORTED_SAMPLERS:
            supported = ", ".join(SUPPORTED_SAMPLERS)
            raise ValueError(f"Amostrador não suportado. Use um destes: {supported}.")
        return value

    @field_validator("scheduler")
    @classmethod
    def _validate_scheduler(cls, value: str) -> str:
        value = value.strip()
        if value not in SUPPORTED_SCHEDULERS:
            supported = ", ".join(SUPPORTED_SCHEDULERS)
            raise ValueError(f"Agendador não suportado. Use um destes: {supported}.")
        return value

    @field_validator("clip_skip")
    @classmethod
    def _validate_clip_skip(cls, value: int) -> int:
        if not MIN_CLIP_SKIP <= value <= MAX_CLIP_SKIP:
            raise ValueError(f"O Clip Skip deve estar entre {MIN_CLIP_SKIP} e {MAX_CLIP_SKIP}.")
        return value

    @field_validator("style")
    @classmethod
    def _validate_style(cls, value: str) -> str:
        value = value.strip().lower() or "none"
        if value not in STYLE_PRESETS:
            valid = ", ".join(sorted(STYLE_PRESETS))
            raise ValueError(f"Estilo desconhecido. Use um destes: {valid}.")
        return value

    @field_validator("vae")
    @classmethod
    def _validate_vae(cls, value: str) -> str:
        value = value.strip() or AUTO_VAE
        if len(value) > 255:
            raise ValueError("O nome do VAE é muito longo.")
        return value

    @field_validator("upscaler")
    @classmethod
    def _validate_upscaler(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        if not value:
            return None
        if len(value) > 255:
            raise ValueError("O nome do upscaler é muito longo.")
        return value

    @field_validator("hires_scale")
    @classmethod
    def _validate_hires_scale(cls, value: float) -> float:
        if not math.isfinite(value) or not MIN_HIRES_SCALE <= value <= MAX_HIRES_SCALE:
            raise ValueError(
                f"A escala do Hires fix deve estar entre {MIN_HIRES_SCALE:g} e {MAX_HIRES_SCALE:g}."
            )
        return round(float(value), 2)

    @field_validator("hires_denoise")
    @classmethod
    def _validate_hires_denoise(cls, value: float) -> float:
        if not math.isfinite(value) or not MIN_HIRES_DENOISE <= value <= MAX_HIRES_DENOISE:
            raise ValueError(
                f"O denoise do Hires fix deve estar entre {MIN_HIRES_DENOISE:g} e "
                f"{MAX_HIRES_DENOISE:g}."
            )
        return round(float(value), 2)

    @field_validator("hires_steps")
    @classmethod
    def _validate_hires_steps(cls, value: int) -> int:
        if not MIN_STEPS <= value <= MAX_STEPS:
            raise ValueError(f"Os passos do Hires fix devem estar entre {MIN_STEPS} e {MAX_STEPS}.")
        return value

    @field_validator("upscale_factor")
    @classmethod
    def _validate_upscale_factor(cls, value: int) -> int:
        if value not in UPSCALE_FACTORS:
            allowed = ", ".join(str(item) for item in UPSCALE_FACTORS)
            raise ValueError(f"O fator de upscale deve ser um destes: {allowed}.")
        return value

    @field_validator("loras")
    @classmethod
    def _validate_loras(cls, value: list[LoraRequest]) -> list[LoraRequest]:
        if len(value) > MAX_LORAS_PER_JOB:
            raise ValueError(f"Use no máximo {MAX_LORAS_PER_JOB} LoRAs por geração.")
        names = [item.name for item in value]
        if len(set(names)) != len(names):
            raise ValueError("Não repita o mesmo LoRA na mesma geração.")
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
            raise ValueError(
                f"O CFG deve estar entre {MIN_CFG:g} e {MAX_CFG:g} "
                "(valores acima de 12 degradam a imagem)."
            )
        return round(float(value), 2)

    @model_validator(mode="after")
    def _validate_pixels(self) -> GenerationRequest:
        if self.mode == "img2img" and not self.source_image_id:
            raise ValueError("O modo img2img exige o campo source_image_id.")
        if self.width * self.height > MAX_PIXELS:
            max_pixels = f"{MAX_PIXELS:,}".replace(",", ".")
            raise ValueError(
                f"A resolução máxima é de {max_pixels} pixels (por exemplo, 1024 × 1024)."
            )
        total_steps = self.steps + (self.hires_steps if self.hires_fix else 0)
        if total_steps > MAX_TOTAL_STEPS:
            raise ValueError(
                f"O orçamento total de passos ({total_steps}) excede o máximo permitido "
                f"de {MAX_TOTAL_STEPS} passos (passos base + passos do Hires)."
            )
        plan = compute_render_plan(
            self.width,
            self.height,
            hires_fix=self.hires_fix,
            hires_scale=self.hires_scale,
            upscale_factor=self.upscale_factor,
        )
        if diffusion_exceeds_limit(plan):
            max_mp = format_megapixels(MAX_DIFFUSION_PIXELS)
            raise ValueError(
                "Com Hires fix esta resolução passaria dos limites de difusão "
                f"({plan.diffusion_width} × {plan.diffusion_height} px; máximo de "
                f"{MAX_DIFFUSION_DIMENSION} px por lado e {max_mp} megapixel). "
                "Reduza a resolução base, o fator de hires ou use 'Rápida'."
            )
        return self


def _validate_dimension(value: int, label: str) -> int:
    if not MIN_DIMENSION <= value <= MAX_DIMENSION:
        raise ValueError(f"{label} deve estar entre {MIN_DIMENSION} e {MAX_DIMENSION} pixels.")
    if value % DIMENSION_STEP != 0:
        raise ValueError(f"{label} deve ser múltipla de {DIMENSION_STEP} pixels.")
    return value


class ResearchSourceOut(BaseModel):
    title: str
    url: str
    snippet: str = ""


class PromptResearchRequest(BaseModel):
    """Pedido de pesquisa visual na web via Tempest-AI."""

    model_config = ConfigDict(extra="forbid")

    prompt: str = Field(description="Descrição/assunto a pesquisar na web.")
    style: str = Field(default="none", description="Estilo desejado (ajuda a direcionar o prompt).")
    language: str | None = Field(
        default=None, description="Idioma opcional para o SearXNG (ex.: en, pt-BR)."
    )

    @field_validator("prompt")
    @classmethod
    def _validate_research_prompt(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("Informe um assunto ou prompt para pesquisar.")
        if len(value) > MAX_PROMPT_LENGTH:
            raise ValueError(f"O prompt deve ter no máximo {MAX_PROMPT_LENGTH} caracteres.")
        return value


class PromptResearchOut(BaseModel):
    original_prompt: str
    enriched_prompt: str
    summary: str
    query: str
    sources: list[ResearchSourceOut] = Field(default_factory=list)
    used_llm: bool = False
    used_extract: bool = False
    cached: bool = False


class TempestStatusOut(BaseModel):
    configured: bool
    url: str


class UpscaleImageRequest(BaseModel):
    """Solicitação de aprimoramento HD (upscale 2x/4x sob demanda) de uma imagem existente."""

    model_config = ConfigDict(extra="forbid")

    upscale_factor: int = Field(default=2, description="Fator de ampliação (2 ou 4).")
    upscaler: str | None = Field(
        default=None, description="Upscaler específico em models/upscale_models (opcional)."
    )
    refine: bool = Field(
        default=False,
        description="Executa um refino leve de difusão pós-upscale para micro-detalhes.",
    )
    denoise: float = Field(
        default=0.28, description="Força do refino leve quando refine=true (0,15 a 0,55)."
    )
    steps: int = Field(default=10, description="Passos do refino leve quando refine=true (4 a 20).")
    sharpen: bool = Field(
        default=True, description="Aplica nitidez sutil final após redução Lanczos."
    )

    @field_validator("upscale_factor")
    @classmethod
    def _validate_factor(cls, value: int) -> int:
        if value not in (2, 4):
            raise ValueError("O fator de upscale sob demanda deve ser 2 ou 4.")
        return value

    @field_validator("denoise")
    @classmethod
    def _validate_refine_denoise(cls, value: float) -> float:
        if not math.isfinite(value) or not 0.15 <= value <= 0.55:
            raise ValueError("O denoise do refino HD deve estar entre 0,15 e 0,55.")
        return round(float(value), 2)

    @field_validator("steps")
    @classmethod
    def _validate_refine_steps(cls, value: int) -> int:
        if not 4 <= value <= 20:
            raise ValueError("Os passos do refino HD devem estar entre 4 e 20.")
        return value


class LoraOut(BaseModel):
    name: str
    strength_model: float
    strength_clip: float


def _default_stage_for_status(status: GenerationStatus) -> str:
    if status == GenerationStatus.QUEUED:
        return GenerationStage.QUEUED.value
    if status == GenerationStatus.RUNNING:
        return GenerationStage.PREPARING.value
    if status == GenerationStatus.COMPLETED:
        return GenerationStage.COMPLETED.value
    if status == GenerationStatus.CANCELLED:
        return GenerationStage.CANCELLED.value
    return GenerationStage.FAILED.value


def _generation_params(generation: Generation) -> dict[str, Any]:
    params = generation.params if isinstance(generation.params, dict) else {}
    plan = params.get("render_plan") if isinstance(params.get("render_plan"), dict) else {}
    loras_raw = params.get("loras") if isinstance(params.get("loras"), list) else []
    original_negative = params.get("original_negative_prompt")
    if not isinstance(original_negative, str):
        original_negative = generation.negative_prompt
    loras: list[LoraOut] = []
    for item in loras_raw:
        if not isinstance(item, dict):
            continue
        try:
            loras.append(LoraOut.model_validate(item))
        except Exception:  # pragma: no cover - dados antigos/corrompidos
            continue
    stage = params.get("stage")
    if not isinstance(stage, str) or not stage:
        stage = _default_stage_for_status(generation.status)
    metrics = params.get("metrics") if isinstance(params.get("metrics"), dict) else None
    source_image_id = params.get("source_image_id")
    if not isinstance(source_image_id, str) or not source_image_id:
        source_image_id = None
    web_research = params.get("web_research")
    if not isinstance(web_research, dict):
        web_research = None
    return {
        "style": str(params.get("style", "none")),
        "original_prompt": str(params.get("original_prompt", generation.prompt)),
        "original_negative_prompt": original_negative,
        "clip_skip": int(params.get("clip_skip", DEFAULT_CLIP_SKIP)),
        "vae": str(params.get("vae", EMBEDDED_VAE)),
        "hires_fix": bool(params.get("hires_fix", False)),
        "hires_scale": float(params.get("hires_scale", DEFAULT_HIRES_SCALE)),
        "hires_denoise": float(params.get("hires_denoise", DEFAULT_HIRES_DENOISE)),
        "hires_steps": int(params.get("hires_steps", DEFAULT_HIRES_STEPS)),
        "hires_mode": str(params.get("hires_mode", "latent")),
        "detail_enhance": str(params.get("detail_enhance", DEFAULT_DETAIL_ENHANCE)),
        "sharpen": bool(params.get("sharpen", False)),
        "web_search": bool(params.get("web_search", False)),
        "web_research": web_research,
        "denoise": float(params.get("denoise", 1.0)),
        "source_image_id": source_image_id,
        "source_image_url": f"/api/images/{source_image_id}/file" if source_image_id else None,
        "upscale_factor": int(params.get("upscale_factor", 0)),
        "upscaler": params.get("upscaler"),
        "loras": loras,
        "output_width": int(plan.get("output_width", generation.width)),
        "output_height": int(plan.get("output_height", generation.height)),
        "stage": stage,
        "stage_label": stage_label(stage),
        "metrics": metrics,
    }


class ImageOut(BaseModel):
    id: str
    generation_id: str
    position: int
    seed: int
    width: int
    height: int
    base_width: int
    base_height: int
    file_size: int
    created_at: datetime
    prompt: str
    original_prompt: str
    negative_prompt: str
    original_negative_prompt: str
    model: str
    mode: str
    steps: int
    cfg: float
    sampler: str
    scheduler: str
    style: str
    clip_skip: int
    vae: str
    hires_fix: bool
    hires_scale: float
    hires_denoise: float
    hires_steps: int
    hires_mode: str = "latent"
    detail_enhance: str = "off"
    sharpen: bool = False
    web_search: bool = False
    web_research: dict[str, Any] | None = None
    denoise: float = 1.0
    source_image_id: str | None = None
    source_image_url: str | None = None
    upscale_factor: int
    upscaler: str | None
    loras: list[LoraOut] = Field(default_factory=list)
    metrics: dict[str, Any] | None = None
    url: str
    thumbnail_url: str
    download_url: str

    @classmethod
    def from_db(cls, image: Image, generation: Generation | None = None) -> ImageOut:
        gen = generation or image.generation
        meta = _generation_params(gen)
        return cls(
            id=image.id,
            generation_id=image.generation_id,
            position=image.position,
            seed=image.seed,
            width=image.width,
            height=image.height,
            base_width=gen.width,
            base_height=gen.height,
            file_size=image.file_size,
            created_at=image.created_at,
            prompt=gen.prompt,
            negative_prompt=gen.negative_prompt,
            original_negative_prompt=meta["original_negative_prompt"],
            model=gen.model,
            mode=gen.mode,
            steps=gen.steps,
            cfg=gen.cfg,
            sampler=gen.sampler,
            scheduler=gen.scheduler,
            style=meta["style"],
            original_prompt=meta["original_prompt"],
            clip_skip=meta["clip_skip"],
            vae=meta["vae"],
            hires_fix=meta["hires_fix"],
            hires_scale=meta["hires_scale"],
            hires_denoise=meta["hires_denoise"],
            hires_steps=meta["hires_steps"],
            hires_mode=meta["hires_mode"],
            detail_enhance=meta["detail_enhance"],
            sharpen=meta["sharpen"],
            web_search=meta["web_search"],
            web_research=meta["web_research"],
            denoise=meta["denoise"],
            source_image_id=meta["source_image_id"],
            source_image_url=meta["source_image_url"],
            upscale_factor=meta["upscale_factor"],
            upscaler=meta["upscaler"],
            loras=meta["loras"],
            metrics=meta["metrics"],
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
    stage: str = GenerationStage.QUEUED.value
    stage_label: str = "Na fila"
    mode: str
    prompt: str
    original_prompt: str
    negative_prompt: str
    original_negative_prompt: str
    model: str
    width: int
    height: int
    output_width: int
    output_height: int
    count: int
    seed: int
    steps: int
    cfg: float
    sampler: str
    scheduler: str
    style: str
    clip_skip: int
    vae: str
    hires_fix: bool
    hires_scale: float
    hires_denoise: float
    hires_steps: int
    hires_mode: str = "latent"
    detail_enhance: str = "off"
    sharpen: bool = False
    web_search: bool = False
    web_research: dict[str, Any] | None = None
    denoise: float = 1.0
    source_image_id: str | None = None
    source_image_url: str | None = None
    upscale_factor: int
    upscaler: str | None
    loras: list[LoraOut] = Field(default_factory=list)
    progress: float
    current_step: int
    total_steps: int
    current_image: int
    queue_position: int | None = None
    error: str | None = None
    metrics: dict[str, Any] | None = None
    created_at: datetime
    started_at: datetime | None = None
    completed_at: datetime | None = None
    images: list[ImageOut] = Field(default_factory=list)

    @classmethod
    def from_db(cls, generation: Generation, queue_position: int | None = None) -> GenerationOut:
        meta = _generation_params(generation)
        images = [
            ImageOut.from_db(image, generation)
            for image in sorted(generation.images, key=lambda item: item.position)
        ]
        return cls(
            id=generation.id,
            status=generation.status,
            stage=meta["stage"],
            stage_label=meta["stage_label"],
            mode=generation.mode,
            prompt=generation.prompt,
            original_prompt=meta["original_prompt"],
            negative_prompt=generation.negative_prompt,
            original_negative_prompt=meta["original_negative_prompt"],
            model=generation.model,
            width=generation.width,
            height=generation.height,
            output_width=meta["output_width"],
            output_height=meta["output_height"],
            count=generation.count,
            seed=generation.seed,
            steps=generation.steps,
            cfg=generation.cfg,
            sampler=generation.sampler,
            scheduler=generation.scheduler,
            style=meta["style"],
            clip_skip=meta["clip_skip"],
            vae=meta["vae"],
            hires_fix=meta["hires_fix"],
            hires_scale=meta["hires_scale"],
            hires_denoise=meta["hires_denoise"],
            hires_steps=meta["hires_steps"],
            hires_mode=meta["hires_mode"],
            detail_enhance=meta["detail_enhance"],
            sharpen=meta["sharpen"],
            web_search=meta["web_search"],
            web_research=meta["web_research"],
            denoise=meta["denoise"],
            source_image_id=meta["source_image_id"],
            source_image_url=meta["source_image_url"],
            upscale_factor=meta["upscale_factor"],
            upscaler=meta["upscaler"],
            loras=meta["loras"],
            progress=generation.progress,
            current_step=generation.current_step,
            total_steps=generation.total_steps,
            current_image=generation.current_image,
            queue_position=queue_position,
            error=generation.error,
            metrics=meta["metrics"],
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


class ChatGenerationOptions(BaseModel):
    """Opções opcionais de geração usadas pelos turnos do chat criativo."""

    model_config = ConfigDict(extra="forbid")

    negative_prompt: str = Field(default="", description="Prompt negativo para a cena.")
    model: str | None = Field(default=None, description="Checkpoint a usar (padrão do estúdio).")
    width: int = Field(default=DEFAULT_WIDTH, description="Largura base em pixels.")
    height: int = Field(default=DEFAULT_HEIGHT, description="Altura base em pixels.")
    count: int = Field(default=DEFAULT_COUNT, description="Quantidade de imagens (1 a 4).")
    seed: int = Field(default=RANDOM_SEED, description="Seed base; -1 para aleatória.")
    steps: int = Field(default=DEFAULT_STEPS, description="Número de etapas da primeira passada.")
    cfg: float = Field(default=DEFAULT_CFG, description="Escala de orientação (CFG).")
    mode: str = Field(default="txt2img", description="Modo de geração.")
    sampler: str = Field(default=DEFAULT_SAMPLER, description="Amostrador do ComfyUI.")
    scheduler: str = Field(default=DEFAULT_SCHEDULER, description="Agendador do ComfyUI.")
    clip_skip: int = Field(
        default=DEFAULT_CLIP_SKIP, description="Camadas finais do CLIP ignoradas."
    )
    style: str = Field(default="none", description="Preset de estilo aplicado no backend.")
    vae: str = Field(default=AUTO_VAE, description="VAE automático, embutido ou específico.")
    hires_fix: bool = Field(default=DEFAULT_HIRES_FIX, description="Ativa a segunda passada.")
    hires_scale: float = Field(default=DEFAULT_HIRES_SCALE, description="Escala do Hires fix.")
    hires_denoise: float = Field(default=DEFAULT_HIRES_DENOISE, description="Denoise do Hires fix.")
    hires_steps: int = Field(default=DEFAULT_HIRES_STEPS, description="Passos do Hires fix.")
    hires_mode: str = Field(default=DEFAULT_HIRES_MODE, description="Modo do Hires fix.")
    detail_enhance: str = Field(default=DEFAULT_DETAIL_ENHANCE, description="Realce de detalhes.")
    sharpen: bool = Field(default=False, description="Aplica nitidez sutil pós-geração.")
    web_search: bool = Field(default=False, description="Pesquisa visual opcional na Tempest-AI.")
    source_image_id: str | None = Field(default=None, description="Imagem base opcional.")
    denoise: float = Field(default=DEFAULT_IMG2IMG_DENOISE, description="Denoise do img2img.")
    upscale_factor: int = Field(default=DEFAULT_UPSCALE_FACTOR, description="Upscale opcional.")
    upscaler: str | None = Field(default=None, description="Upscaler específico.")
    loras: list[LoraRequest] = Field(default_factory=list, description="LoRAs em sequência.")


class ChatConversationCreate(BaseModel):
    """Criação opcional de uma nova conversa com título personalizado."""

    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(default=None, description="Título da conversa (opcional).")

    @field_validator("title")
    @classmethod
    def _validate_title(cls, value: str | None) -> str | None:
        if value is None:
            return None
        cleaned = " ".join(value.split())
        if not cleaned:
            return None
        if len(cleaned) > MAX_CHAT_TITLE_LENGTH:
            raise ValueError(
                f"O título do chat deve ter no máximo {MAX_CHAT_TITLE_LENGTH} caracteres."
            )
        return cleaned


class ChatMessageCreate(BaseModel):
    """Mensagem enviada pelo usuário ao bot local."""

    model_config = ConfigDict(extra="forbid")

    message: str = Field(description="Mensagem ou comando para o bot do chat.")
    generation: ChatGenerationOptions | None = Field(
        default=None, description="Parâmetros de geração aplicados quando o turno gerar imagem."
    )

    @field_validator("message")
    @classmethod
    def _validate_message(cls, value: str) -> str:
        cleaned = " ".join(value.split())
        if not cleaned:
            raise ValueError("A mensagem não pode estar vazia.")
        if len(cleaned) > MAX_CHAT_MESSAGE_LENGTH:
            raise ValueError(
                f"A mensagem deve ter no máximo {MAX_CHAT_MESSAGE_LENGTH} caracteres."
            )
        return cleaned


class ChatMessageOut(BaseModel):
    id: str
    conversation_id: str
    role: str
    content: str
    position: int
    generation_id: str | None = None
    generation: GenerationOut | None = None
    meta: dict[str, Any] = Field(default_factory=dict)
    created_at: datetime

    @classmethod
    def from_db(
        cls,
        message: ChatMessage,
        *,
        position_of: Callable[[str], int | None] | None = None,
    ) -> ChatMessageOut:
        generation_out: GenerationOut | None = None
        if message.generation is not None:
            queue_position = (
                position_of(message.generation.id) if position_of is not None else None
            )
            generation_out = GenerationOut.from_db(message.generation, queue_position)
        return cls(
            id=message.id,
            conversation_id=message.conversation_id,
            role=message.role,
            content=message.content,
            position=message.position,
            generation_id=message.generation_id,
            generation=generation_out,
            meta=message.meta if isinstance(message.meta, dict) else {},
            created_at=message.created_at,
        )


class ChatConversationSummaryOut(BaseModel):
    id: str
    title: str
    preview: str
    message_count: int
    current_prompt: str = ""
    created_at: datetime
    updated_at: datetime

    @classmethod
    def from_db(cls, conversation: Conversation) -> ChatConversationSummaryOut:
        state = conversation.state if isinstance(conversation.state, dict) else {}
        current_prompt = state.get("current_prompt")
        return cls(
            id=conversation.id,
            title=conversation.title,
            preview=conversation.preview,
            message_count=conversation.message_count,
            current_prompt=current_prompt if isinstance(current_prompt, str) else "",
            created_at=conversation.created_at,
            updated_at=conversation.updated_at,
        )


class ChatConversationOut(ChatConversationSummaryOut):
    state: dict[str, Any] = Field(default_factory=dict)
    messages: list[ChatMessageOut] = Field(default_factory=list)

    @classmethod
    def from_db(
        cls,
        conversation: Conversation,
        *,
        position_of: Callable[[str], int | None] | None = None,
    ) -> ChatConversationOut:
        summary = ChatConversationSummaryOut.from_db(conversation)
        state = conversation.state if isinstance(conversation.state, dict) else {}
        messages = [
            ChatMessageOut.from_db(message, position_of=position_of)
            for message in sorted(conversation.messages, key=lambda item: item.position)
        ]
        return cls(
            **summary.model_dump(),
            state=state,
            messages=messages,
        )


class ChatConversationListOut(BaseModel):
    items: list[ChatConversationSummaryOut]
    total: int
    limit: int
    offset: int


class ChatTurnOut(BaseModel):
    conversation: ChatConversationOut
    user_message: ChatMessageOut
    assistant_message: ChatMessageOut
    generation: GenerationOut | None = None


class ModelInfoOut(BaseModel):
    name: str
    display_name: str
    family: str
    supported: bool
    reason: str | None = None
    size_bytes: int = 0
    is_default: bool = False
    description: str | None = None
    license: str | None = None
    recommended: bool = False
    is_fast_model: bool = False


class AssetInfoOut(BaseModel):
    name: str
    display_name: str
    size_bytes: int = 0
    recommended: bool = False
    description: str | None = None
    license: str | None = None


class StylePresetOut(BaseModel):
    id: str
    label: str
    description: str
    suffix: str
    negative_extra: str


class ModelListOut(BaseModel):
    models: list[ModelInfoOut]
    default_model: str | None
    models_dir: str
    supported_families: list[str]
    vaes: list[AssetInfoOut] = Field(default_factory=list)
    upscalers: list[AssetInfoOut] = Field(default_factory=list)
    loras: list[AssetInfoOut] = Field(default_factory=list)
    embeddings: list[AssetInfoOut] = Field(default_factory=list)
    default_vae: str | None = None
    default_upscaler: str | None = None
    styles: list[StylePresetOut] = Field(default_factory=list)


class EngineStatusOut(BaseModel):
    online: bool
    busy: bool = False
    consecutive_failures: int = 0
    url: str
    version: str | None = None
    device_name: str | None = None
    vram_total_mb: int | None = None
    vram_free_mb: int | None = None
    error: str | None = None
    checked_at: datetime


class ProfileLimitsOut(BaseModel):
    profile: str
    max_steps: int
    max_hires_steps: int
    max_total_steps: int
    max_cfg: float
    warn_cfg: float
    warn_total_steps: int
    max_diffusion_dimension: int
    max_diffusion_pixels: int
    max_output_dimension: int
    max_output_pixels: int
    max_hires_scale_large_base: float
    allow_hires_above_1_5_with_upscale: bool
    max_count_hires: int
    max_count_upscale: int

    @classmethod
    def from_limits(cls, limits: ProfileLimits) -> ProfileLimitsOut:
        return cls(
            profile=limits.profile,
            max_steps=limits.max_steps,
            max_hires_steps=limits.max_hires_steps,
            max_total_steps=limits.max_total_steps,
            max_cfg=limits.max_cfg,
            warn_cfg=limits.warn_cfg,
            warn_total_steps=limits.warn_total_steps,
            max_diffusion_dimension=limits.max_diffusion_dimension,
            max_diffusion_pixels=limits.max_diffusion_pixels,
            max_output_dimension=limits.max_output_dimension,
            max_output_pixels=limits.max_output_pixels,
            max_hires_scale_large_base=limits.max_hires_scale_large_base,
            allow_hires_above_1_5_with_upscale=limits.allow_hires_above_1_5_with_upscale,
            max_count_hires=limits.max_count_hires,
            max_count_upscale=limits.max_count_upscale,
        )


class SystemResourcesOut(BaseModel):
    profile: str
    ram_total_mb: int | None = None
    ram_available_mb: int | None = None
    swap_total_mb: int | None = None
    swap_used_mb: int | None = None
    limits: ProfileLimitsOut


class QueueStatsOut(BaseModel):
    queued: int
    running: int


class HealthResponse(BaseModel):
    status: str = "ok"
    name: str
    version: str
    engine: EngineStatusOut
    queue: QueueStatsOut
    system: SystemResourcesOut | None = None
    tempest: TempestStatusOut | None = None


class ErrorResponse(BaseModel):
    detail: Any
