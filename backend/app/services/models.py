"""Catálogo de checkpoints disponíveis na pasta de modelos do ComfyUI."""

from __future__ import annotations

import logging
import re
from pathlib import Path

from app.constants import SUPPORTED_MODEL_FAMILIES
from app.domain import ModelFamily
from app.exceptions import (
    ModelNotInstalledError,
    UnknownModelError,
    UnsupportedModelError,
)
from app.schemas import ModelInfoOut

logger = logging.getLogger(__name__)

MODEL_EXTENSIONS = frozenset({".safetensors", ".ckpt", ".pt", ".pth"})

_XL_NAME_TOKENS = frozenset({"sdxl", "xl", "pony", "illustrious", "noobai", "sd_xl", "sdxl1"})
_SD3_NAME_TOKENS = frozenset({"sd3", "sd35", "sd3.5"})


def detect_model_family(filename: str) -> str:
    """Infere a família do checkpoint pelo nome do arquivo (heurística)."""
    path = Path(filename)
    stem = path.stem.lower()
    tokens = {token for token in re.split(r"[^a-z0-9]+", stem) if token}
    compact = re.sub(r"[^a-z0-9]", "", stem)

    if "flux" in tokens or compact.startswith("flux") or "flux1" in tokens:
        return ModelFamily.FLUX.value
    if tokens & _SD3_NAME_TOKENS or "stablediffusion3" in compact or "sd3.5" in compact:
        return ModelFamily.SD3.value
    if tokens & _XL_NAME_TOKENS or "sdxl" in compact or "sdxl" in tokens:
        return ModelFamily.SDXL.value
    if any(
        token.endswith("xl")
        and token not in {"xl"}
        and not token.endswith("pxl")
        and len(token) > 3
        for token in tokens
    ):
        return ModelFamily.SDXL.value
    return ModelFamily.SD15.value


def display_name_for(filename: str) -> str:
    stem = Path(filename).stem
    pretty = re.sub(r"[_\-]+", " ", stem).strip()
    pretty = re.sub(r"\s+", " ", pretty)
    return pretty or filename


class ModelCatalog:
    def __init__(self, models_dir: Path, default_model: str | None = None) -> None:
        self.models_dir = models_dir
        self.default_model = default_model

    def scan(self) -> list[ModelInfoOut]:
        models: list[ModelInfoOut] = []
        root = self.models_dir
        if not root.is_dir():
            return models
        for path in sorted(root.rglob("*")):
            if not path.is_file() or path.suffix.lower() not in MODEL_EXTENSIONS:
                continue
            name = path.relative_to(root).as_posix()
            if any(part.startswith(".") for part in path.relative_to(root).parts):
                continue
            try:
                size_bytes = path.stat().st_size
            except OSError:
                continue
            family = detect_model_family(name)
            supported = family in SUPPORTED_MODEL_FAMILIES
            reason = None
            if not supported:
                reason = (
                    f"Modelos da família {family.upper()} ainda não são suportados nesta "
                    "versão. Use um checkpoint Stable Diffusion 1.5."
                )
            models.append(
                ModelInfoOut(
                    name=name,
                    display_name=display_name_for(name),
                    family=family,
                    supported=supported,
                    reason=reason,
                    size_bytes=size_bytes,
                )
            )
        default = self._pick_default(models)
        for model in models:
            model.is_default = model.name == default
        models.sort(
            key=lambda item: (
                not item.is_default,
                not item.supported,
                "/" in item.name,
                item.display_name.lower(),
            )
        )
        return models

    def _pick_default(self, models: list[ModelInfoOut]) -> str | None:
        if not models:
            return None
        if self.default_model:
            for model in models:
                if model.name == self.default_model:
                    return model.name
            logger.warning(
                "SHADOW_DEFAULT_MODEL='%s' não encontrado em %s; usando o primeiro disponível.",
                self.default_model,
                self.models_dir,
            )
        candidates = sorted(
            models, key=lambda model: (not model.supported, "/" in model.name, model.name.lower())
        )
        return candidates[0].name

    def list_models(self) -> tuple[list[ModelInfoOut], str | None]:
        models = self.scan()
        default = next((model.name for model in models if model.is_default), None)
        return models, default

    def find(self, name: str) -> ModelInfoOut | None:
        for model in self.scan():
            if model.name == name:
                return model
        return None

    def resolve(self, requested: str | None) -> ModelInfoOut:
        models = self.scan()
        if not models:
            raise ModelNotInstalledError(
                f"Nenhum modelo encontrado em {self.models_dir}. "
                "Baixe um checkpoint Stable Diffusion 1.5 (por exemplo, "
                "v1-5-pruned-emaonly.safetensors) usando ./scripts/download_model.sh."
            )
        if requested:
            record = next((model for model in models if model.name == requested), None)
            if record is None:
                raise UnknownModelError(
                    f"O modelo '{requested}' não está disponível na pasta de checkpoints."
                )
        else:
            record = next((model for model in models if model.is_default), models[0])
        if not record.supported:
            raise UnsupportedModelError(
                record.reason or "Esta família de modelo ainda não é suportada."
            )
        return record
