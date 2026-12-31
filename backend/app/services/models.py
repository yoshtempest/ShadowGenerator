"""Catálogo de checkpoints, VAEs, upscalers e LoRAs na pasta de modelos do ComfyUI."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from pathlib import Path

from app.constants import EMBEDDED_VAE, SUPPORTED_MODEL_FAMILIES
from app.domain import ModelFamily
from app.exceptions import (
    AssetNotInstalledError,
    ModelNotInstalledError,
    UnknownAssetError,
    UnknownModelError,
    UnsupportedModelError,
)
from app.schemas import AssetInfoOut, ModelInfoOut

logger = logging.getLogger(__name__)

MODEL_EXTENSIONS = frozenset({".safetensors", ".ckpt", ".pt", ".pth"})
ASSET_EXTENSIONS = frozenset({".safetensors", ".ckpt", ".pt", ".pth"})

_XL_NAME_TOKENS = frozenset({"sdxl", "xl", "pony", "illustrious", "noobai", "sd_xl", "sdxl1"})
_SD3_NAME_TOKENS = frozenset({"sd3", "sd35", "sd3.5"})


@dataclass(frozen=True)
class CuratedAsset:
    display_name: str
    description: str
    license: str
    recommended: bool = False
    priority: int = 0


# Metadados curados (nome do arquivo -> informações exibidas na interface).
CURATED_MODELS: dict[str, CuratedAsset] = {
    "DreamShaper_8_pruned.safetensors": CuratedAsset(
        display_name="DreamShaper 8",
        description="Versátil: fantasia, ilustração, retratos e cenas gerais.",
        license="CreativeML OpenRAIL-M",
        recommended=True,
        priority=10,
    ),
    "Realistic_Vision_V6.0_NV_B1_fp16.safetensors": CuratedAsset(
        display_name="Realistic Vision V6.0 B1",
        description="Fotorrealismo, retratos, pele natural e iluminação realista.",
        license="CreativeML OpenRAIL-M",
        recommended=True,
        priority=9,
    ),
    "v1-5-pruned-emaonly.safetensors": CuratedAsset(
        display_name="Stable Diffusion 1.5 (base)",
        description="Checkpoint original de pesquisa; útil para comparação.",
        license="CreativeML OpenRAIL-M",
        recommended=False,
        priority=1,
    ),
}

CURATED_VAES: dict[str, CuratedAsset] = {
    "vae-ft-mse-840000-ema-pruned.safetensors": CuratedAsset(
        display_name="VAE MSE 840000 (recomendado)",
        description="VAE oficial afinado no MSE: melhora cor, contraste e rostos.",
        license="CreativeML OpenRAIL-M",
        recommended=True,
        priority=10,
    ),
}

CURATED_UPSCALERS: dict[str, CuratedAsset] = {
    "RealESRGAN_x4plus.pth": CuratedAsset(
        display_name="Real-ESRGAN x4plus",
        description="Upscale 4× para fotografia e uso geral.",
        license="BSD-3-Clause (Real-ESRGAN)",
        recommended=True,
        priority=10,
    ),
    "4x-UltraSharp.pth": CuratedAsset(
        display_name="4x-UltraSharp",
        description="Upscale 4× para ilustrações, fantasia e arte digital.",
        license="CreativeML OpenRAIL-M",
        recommended=False,
        priority=8,
    ),
}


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


def _scan_names(
    root: Path, extensions: frozenset[str]
) -> list[tuple[str, Path]]:
    entries: list[tuple[str, Path]] = []
    if not root.is_dir():
        return entries
    for path in sorted(root.rglob("*")):
        if not path.is_file() or path.suffix.lower() not in extensions:
            continue
        relative = path.relative_to(root)
        if any(part.startswith(".") for part in relative.parts):
            continue
        entries.append((relative.as_posix(), path))
    return entries


class ModelCatalog:
    def __init__(self, models_dir: Path, default_model: str | None = None) -> None:
        self.models_dir = models_dir
        self.default_model = default_model

    # ------------------------------------------------------------------ assets
    @property
    def assets_root(self) -> Path:
        """Pasta models/ do ComfyUI (pai da pasta de checkpoints)."""
        return self.models_dir.parent

    @property
    def vae_dir(self) -> Path:
        return self.assets_root / "vae"

    @property
    def upscale_dir(self) -> Path:
        return self.assets_root / "upscale_models"

    @property
    def lora_dir(self) -> Path:
        return self.assets_root / "loras"

    def _scan_assets(
        self, directory: Path, curated: dict[str, CuratedAsset]
    ) -> list[AssetInfoOut]:
        assets: list[AssetInfoOut] = []
        for name, path in _scan_names(directory, ASSET_EXTENSIONS):
            try:
                size_bytes = path.stat().st_size
            except OSError:
                continue
            meta = curated.get(path.name) or curated.get(name)
            assets.append(
                AssetInfoOut(
                    name=name,
                    display_name=meta.display_name if meta else display_name_for(name),
                    size_bytes=size_bytes,
                    recommended=bool(meta and meta.recommended),
                    description=meta.description if meta else None,
                    license=meta.license if meta else None,
                )
            )
        assets.sort(
            key=lambda item: (
                not item.recommended,
                -self._asset_priority(item.name, curated),
                item.display_name.lower(),
                item.name,
            )
        )
        return assets

    @staticmethod
    def _asset_priority(name: str, curated: dict[str, CuratedAsset]) -> int:
        meta = curated.get(Path(name).name) or curated.get(name)
        return meta.priority if meta else 0

    def list_vaes(self) -> list[AssetInfoOut]:
        return self._scan_assets(self.vae_dir, CURATED_VAES)

    def list_upscalers(self) -> list[AssetInfoOut]:
        return self._scan_assets(self.upscale_dir, CURATED_UPSCALERS)

    def list_loras(self) -> list[AssetInfoOut]:
        return self._scan_assets(self.lora_dir, {})

    def default_vae(self) -> str | None:
        vaes = self.list_vaes()
        if not vaes:
            return None
        return vaes[0].name

    def default_upscaler(self) -> str | None:
        upscalers = self.list_upscalers()
        if not upscalers:
            return None
        return upscalers[0].name

    def resolve_vae(self, requested: str) -> str:
        """Resolve 'auto'/'embedded' ou valida um arquivo em models/vae."""
        value = (requested or "auto").strip()
        if value == "embedded":
            return EMBEDDED_VAE
        available = self.list_vaes()
        if value in ("", "auto"):
            return available[0].name if available else EMBEDDED_VAE
        if not any(item.name == value for item in available):
            raise UnknownAssetError(
                f"O VAE '{value}' não está instalado em {self.vae_dir}. "
                "Escolha outro VAE ou use 'Automático'."
            )
        return value

    def resolve_upscaler(self, requested: str | None) -> str:
        available = self.list_upscalers()
        if requested:
            if not any(item.name == requested for item in available):
                raise UnknownAssetError(
                    f"O upscaler '{requested}' não está instalado em {self.upscale_dir}."
                )
            return requested
        if not available:
            raise AssetNotInstalledError(
                "Nenhum modelo de upscale instalado em models/upscale_models. "
                "Rode ./scripts/download_models.sh ou desative o upscale."
            )
        return available[0].name

    def validate_loras(self, names: list[str]) -> None:
        if not names:
            return
        available = {item.name for item in self.list_loras()}
        missing = [name for name in names if name not in available]
        if missing:
            listed = ", ".join(missing)
            raise UnknownAssetError(
                f"LoRA(s) não encontrado(s) em {self.lora_dir}: {listed}."
            )

    # ------------------------------------------------------------------ modelos
    def scan(self) -> list[ModelInfoOut]:
        models: list[ModelInfoOut] = []
        root = self.models_dir
        if not root.is_dir():
            return models
        for path in sorted(root.rglob("*")):
            if not path.is_file() or path.suffix.lower() not in MODEL_EXTENSIONS:
                continue
            relative = path.relative_to(root)
            if any(part.startswith(".") for part in relative.parts):
                continue
            name = relative.as_posix()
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
            curated = CURATED_MODELS.get(path.name) or CURATED_MODELS.get(name)
            models.append(
                ModelInfoOut(
                    name=name,
                    display_name=curated.display_name if curated else display_name_for(name),
                    family=family,
                    supported=supported,
                    reason=reason,
                    size_bytes=size_bytes,
                    description=curated.description if curated else None,
                    license=curated.license if curated else None,
                    recommended=bool(curated and curated.recommended),
                )
            )
        default = self._pick_default(models)
        for model in models:
            model.is_default = model.name == default
        models.sort(
            key=lambda item: (
                not item.is_default,
                not item.supported,
                not item.recommended,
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
        supported = [model for model in models if model.supported]
        if not supported:
            return min(models, key=lambda model: model.name.lower()).name
        # Prefere finetunes curados recomendados; o checkpoint base fica como comparação.
        def rank(model: ModelInfoOut) -> tuple[int, int, str, str]:
            curated = CURATED_MODELS.get(Path(model.name).name)
            priority = curated.priority if curated else 0
            return (
                0 if model.recommended else 1,
                -priority,
                "/" in model.name,
                model.name.lower(),
            )

        return min(supported, key=rank).name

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
                "DreamShaper 8) usando ./scripts/download_models.sh."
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
