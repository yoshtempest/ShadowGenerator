"""Tipos de domínio compartilhados entre persistência, schemas e motor."""

from __future__ import annotations

from enum import StrEnum


class GenerationStatus(StrEnum):
    QUEUED = "queued"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


ACTIVE_STATUSES = frozenset({GenerationStatus.QUEUED, GenerationStatus.RUNNING})


class GenerationStage(StrEnum):
    QUEUED = "queued"
    RESEARCHING = "researching"
    PREPARING = "preparing"
    BASE = "base"
    HIRES = "hires"
    VAE = "vae"
    UPSCALE = "upscale"
    SAVING = "saving"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


STAGE_LABELS: dict[str, str] = {
    GenerationStage.QUEUED.value: "Na fila",
    GenerationStage.RESEARCHING.value: "Pesquisando na web (Tempest-AI)",
    GenerationStage.PREPARING.value: "Preparando modelo",
    GenerationStage.BASE.value: "Difusão base",
    GenerationStage.HIRES.value: "Refino Hires fix",
    GenerationStage.VAE.value: "Decodificando VAE",
    GenerationStage.UPSCALE.value: "Aplicando upscale",
    GenerationStage.SAVING.value: "Salvando imagem",
    GenerationStage.COMPLETED.value: "Concluída",
    GenerationStage.FAILED.value: "Falhou",
    GenerationStage.CANCELLED.value: "Cancelada",
}


def stage_label(stage: str) -> str:
    return STAGE_LABELS.get(stage, stage)


class ModelFamily(StrEnum):
    SD15 = "sd15"
    SDXL = "sdxl"
    SD3 = "sd3"
    FLUX = "flux"
    UNKNOWN = "unknown"
