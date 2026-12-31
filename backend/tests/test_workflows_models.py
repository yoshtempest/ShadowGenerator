from __future__ import annotations

from pathlib import Path

import pytest

from app.engine.base import GenerationSpec
from app.engine.comfy_engine import humanize_comfy_error
from app.engine.workflows import workflow_registry
from app.engine.workflows.sd15_txt2img import (
    NODE_CHECKPOINT,
    NODE_DECODE,
    NODE_LATENT,
    NODE_NEGATIVE,
    NODE_POSITIVE,
    NODE_SAMPLER,
    NODE_SAVE,
    build_txt2img_sd15,
)
from app.exceptions import UnknownModelError, UnsupportedModelError
from app.services.models import ModelCatalog, detect_model_family


def make_spec(**overrides) -> GenerationSpec:
    defaults = {
        "generation_id": "12345678-abcd-ef00-1122-334455667788",
        "image_index": 0,
        "mode": "txt2img",
        "prompt": "guerreiro medieval com armadura dourada",
        "negative_prompt": "borrado",
        "model": "v1-5-pruned-emaonly.safetensors",
        "model_family": "sd15",
        "width": 512,
        "height": 768,
        "steps": 25,
        "cfg": 7.0,
        "seed": 123456,
        "sampler": "dpmpp_2m",
        "scheduler": "karras",
    }
    defaults.update(overrides)
    return GenerationSpec(**defaults)


@pytest.mark.parametrize(
    ("filename", "expected"),
    [
        ("v1-5-pruned-emaonly.safetensors", "sd15"),
        ("realisticVisionV60B1_v51VAE.safetensors", "sd15"),
        ("dreamshaper_8.safetensors", "sd15"),
        ("models/sdxl_model.safetensors", "sdxl"),
        ("juggernautXL_v9.safetensors", "sdxl"),
        ("ponyDiffusionV6XL.safetensors", "sdxl"),
        ("flux1-dev-fp8.safetensors", "flux"),
        ("FLUX.1-schnell.safetensors", "flux"),
        ("sd3.5_large.safetensors", "sd3"),
        ("stable-diffusion-3-medium.safetensors", "sd3"),
    ],
)
def test_detect_model_family(filename: str, expected: str) -> None:
    assert detect_model_family(filename) == expected


def test_catalog_scan_resolve_and_default(tmp_path: Path) -> None:
    models_dir = tmp_path / "models"
    (models_dir / "sub").mkdir(parents=True)
    (models_dir / "aaa_flux.safetensors").write_bytes(b"flux")
    (models_dir / "v1-5-pruned-emaonly.safetensors").write_bytes(b"sd15")
    (models_dir / "sub" / "custom-model.ckpt").write_bytes(b"nested")
    (models_dir / "notes.txt").write_text("não é modelo")
    (models_dir / ".hidden.safetensors").write_bytes(b"hidden")

    catalog = ModelCatalog(models_dir)
    models, default = catalog.list_models()
    names = [model.name for model in models]
    assert "notes.txt" not in names
    assert ".hidden.safetensors" not in names
    assert "sub/custom-model.ckpt" in names
    assert default == "v1-5-pruned-emaonly.safetensors"
    # Suportados vêm primeiro na ordenação.
    assert models[0].supported is True
    assert models[0].is_default is True

    resolved = catalog.resolve(None)
    assert resolved.name == "v1-5-pruned-emaonly.safetensors"
    nested = catalog.resolve("sub/custom-model.ckpt")
    assert nested.family == "sd15"
    with pytest.raises(UnknownModelError):
        catalog.resolve("nao-existe.safetensors")
    with pytest.raises(UnsupportedModelError):
        catalog.resolve("aaa_flux.safetensors")
    assert catalog.find("aaa_flux.safetensors") is not None
    assert catalog.find("nao-existe") is None


def test_catalog_default_model_setting(tmp_path: Path) -> None:
    models_dir = tmp_path / "models"
    models_dir.mkdir()
    (models_dir / "a.safetensors").write_bytes(b"a")
    (models_dir / "b.safetensors").write_bytes(b"b")
    catalog = ModelCatalog(models_dir, default_model="b.safetensors")
    _, default = catalog.list_models()
    assert default == "b.safetensors"
    # Default inválido cai para o primeiro disponível.
    fallback_catalog = ModelCatalog(models_dir, default_model="inexistente.safetensors")
    models, fallback = fallback_catalog.list_models()
    assert fallback == models[0].name


def test_missing_models_dir_returns_empty(tmp_path: Path) -> None:
    catalog = ModelCatalog(tmp_path / "nao-existe")
    assert catalog.list_models() == ([], None)


def test_sd15_txt2img_workflow_structure() -> None:
    spec = make_spec(image_index=2)
    graph = build_txt2img_sd15(spec)

    assert set(graph) == {
        NODE_CHECKPOINT,
        NODE_POSITIVE,
        NODE_NEGATIVE,
        NODE_LATENT,
        NODE_SAMPLER,
        NODE_DECODE,
        NODE_SAVE,
    }
    assert graph[NODE_CHECKPOINT]["class_type"] == "CheckpointLoaderSimple"
    assert graph[NODE_CHECKPOINT]["inputs"]["ckpt_name"] == spec.model
    assert graph[NODE_POSITIVE]["inputs"] == {
        "text": spec.prompt,
        "clip": [NODE_CHECKPOINT, 1],
    }
    assert graph[NODE_NEGATIVE]["inputs"]["text"] == spec.negative_prompt
    assert graph[NODE_LATENT]["inputs"] == {
        "width": 512,
        "height": 768,
        "batch_size": 1,
    }
    sampler_inputs = graph[NODE_SAMPLER]["inputs"]
    assert sampler_inputs == {
        "model": [NODE_CHECKPOINT, 0],
        "positive": [NODE_POSITIVE, 0],
        "negative": [NODE_NEGATIVE, 0],
        "latent_image": [NODE_LATENT, 0],
        "seed": 123456,
        "steps": 25,
        "cfg": 7.0,
        "sampler_name": "dpmpp_2m",
        "scheduler": "karras",
        "denoise": 1.0,
    }
    assert graph[NODE_DECODE]["inputs"] == {
        "samples": [NODE_SAMPLER, 0],
        "vae": [NODE_CHECKPOINT, 2],
    }
    assert graph[NODE_SAVE]["inputs"]["images"] == [NODE_DECODE, 0]
    assert graph[NODE_SAVE]["inputs"]["filename_prefix"] == "shadow_12345678_02"


def test_workflow_registry_resolves_supported_modes_and_families() -> None:
    template = workflow_registry.resolve("txt2img", "sd15")
    assert template is not None
    assert template.name == "sd15_txt2img"
    sdxl_template = workflow_registry.resolve("txt2img", "sdxl")
    assert sdxl_template is not None
    assert sdxl_template.name == "sdxl_txt2img"
    assert workflow_registry.resolve("txt2img", "flux") is None
    assert workflow_registry.resolve("img2img", "sd15") is not None
    assert workflow_registry.resolve("upscale", "sd15") is not None
    assert workflow_registry.supported_families("txt2img") == frozenset({"sd15", "sdxl"})
    assert workflow_registry.supported_families("img2img") == frozenset({"sd15", "sdxl"})


@pytest.mark.parametrize(
    ("message", "fragment"),
    [
        ("RuntimeError: CUDA out of memory. Tried to allocate 1.00 GiB", "VRAM insuficiente"),
        ("CheckpointLoaderSimple: checkpoint not found", "não foi encontrado"),
        ("No module named 'foo'", "dependência ausente"),
        ("", "não informou detalhes"),
        ("erro qualquer", "Falha na geração no ComfyUI: erro qualquer"),
    ],
)
def test_humanize_comfy_error(message: str, fragment: str) -> None:
    assert fragment in humanize_comfy_error(message)
