from __future__ import annotations

from pathlib import Path

import pytest

from app.constants import EMBEDDED_VAE, MAX_OUTPUT_DIMENSION, MAX_OUTPUT_PIXELS
from app.engine.base import GenerationSpec, LoraConfig
from app.engine.workflows.sd15_txt2img import (
    NODE_CHECKPOINT,
    NODE_CLIP_SKIP,
    NODE_DECODE,
    NODE_HIRES_SAMPLER,
    NODE_HIRES_UPSCALE,
    NODE_POSITIVE,
    NODE_SAMPLER,
    NODE_SAVE,
    NODE_UPSCALE_IMAGE,
    NODE_UPSCALE_MODEL,
    NODE_UPSCALE_SCALE,
    NODE_VAE,
    WORKFLOW_VERSION,
    build_txt2img_sd15,
    lora_node_id,
)
from app.exceptions import AssetNotInstalledError, UnknownAssetError, UnknownModelError
from app.quality import (
    clamp_output_dimensions,
    compute_render_plan,
    diffusion_exceeds_limit,
    floor_to_step,
    format_megapixels,
    format_pixels,
    round_to_step,
)
from app.services.models import ModelCatalog
from app.styles import compose_negative_prompt, compose_prompt


def make_spec(**overrides) -> GenerationSpec:
    defaults = {
        "generation_id": "12345678-abcd-ef00-1122-334455667788",
        "image_index": 1,
        "mode": "txt2img",
        "prompt": "medieval warrior",
        "negative_prompt": "low quality",
        "model": "DreamShaper_8_pruned.safetensors",
        "model_family": "sd15",
        "width": 512,
        "height": 768,
        "steps": 20,
        "cfg": 7.0,
        "seed": 42,
        "sampler": "dpmpp_2m",
        "scheduler": "karras",
    }
    defaults.update(overrides)
    return GenerationSpec(**defaults)


def test_render_plan_hires_and_upscale_limits() -> None:
    plan = compute_render_plan(
        512, 768, hires_fix=True, hires_scale=1.5, upscale_factor=2
    )
    assert (plan.base_width, plan.base_height) == (512, 768)
    assert (plan.diffusion_width, plan.diffusion_height) == (768, 1152)
    assert (plan.output_width, plan.output_height) == (1360, 2048)
    assert plan.output_width * plan.output_height <= MAX_OUTPUT_PIXELS
    assert not diffusion_exceeds_limit(plan)

    no_hires = compute_render_plan(
        512, 512, hires_fix=False, hires_scale=1.5, upscale_factor=0
    )
    assert (no_hires.diffusion_width, no_hires.diffusion_height) == (512, 512)
    assert (no_hires.output_width, no_hires.output_height) == (512, 512)

    huge = compute_render_plan(1024, 1024, hires_fix=True, hires_scale=2, upscale_factor=0)
    assert diffusion_exceeds_limit(huge)


def test_clamp_output_dimensions_respects_limits_and_step() -> None:
    width, height = clamp_output_dimensions(3000, 1000)
    assert max(width, height) <= MAX_OUTPUT_DIMENSION
    assert width * height <= MAX_OUTPUT_PIXELS
    assert width % 8 == 0 and height % 8 == 0
    # Dentro dos limites não altera.
    assert clamp_output_dimensions(1024, 1536) == (1024, 1536)


def test_round_and_format_helpers() -> None:
    assert round_to_step(512 * 1.5) == 768
    assert round_to_step(1000, 8) == 1000
    assert round_to_step(1, 8) == 8
    assert floor_to_step(2047, 8) == 2040
    assert floor_to_step(3, 8) == 8
    assert format_pixels(1048576) == "1.048.576"
    assert format_megapixels(1_800_000) == "1,8"
    assert format_megapixels(1_000_000) == "1"


def test_style_prompt_composition() -> None:
    assert compose_prompt("medieval warrior", "none") == "medieval warrior"
    assert compose_prompt("medieval warrior,", "unknown") == "medieval warrior,"
    composed = compose_prompt("medieval warrior", "fantasy")
    assert composed.startswith("medieval warrior, ")
    assert "epic fantasy concept art" in composed

    negative = compose_negative_prompt("low quality, blurry", "fantasy")
    assert negative == "low quality, blurry, photo, low detail, flat lighting"
    assert compose_negative_prompt("", "realistic").startswith("cartoon, illustration")
    assert compose_negative_prompt("blurry", "none") == "blurry"
    assert compose_negative_prompt("blurry", "unknown") == "blurry"


def test_catalog_curated_models_and_assets(tmp_path: Path) -> None:
    models_dir = tmp_path / "models" / "checkpoints"
    models_dir.mkdir(parents=True)
    for name in (
        "DreamShaper_8_pruned.safetensors",
        "Realistic_Vision_V6.0_NV_B1_fp16.safetensors",
        "v1-5-pruned-emaonly.safetensors",
        "outro_sdxl.safetensors",
    ):
        (models_dir / name).write_bytes(b"weights")

    vae_dir = tmp_path / "models" / "vae"
    vae_dir.mkdir()
    (vae_dir / "vae-ft-mse-840000-ema-pruned.safetensors").write_bytes(b"vae")
    (vae_dir / "custom-vae.pt").write_bytes(b"vae2")

    upscale_dir = tmp_path / "models" / "upscale_models"
    upscale_dir.mkdir()
    (upscale_dir / "RealESRGAN_x4plus.pth").write_bytes(b"esrgan")
    (upscale_dir / "custom_up.pth").write_bytes(b"up")

    lora_dir = tmp_path / "models" / "loras"
    (lora_dir / "style").mkdir(parents=True)
    (lora_dir / "style" / "detail.safetensors").write_bytes(b"lora")
    (lora_dir / "ignored.txt").write_text("não é LoRA")

    catalog = ModelCatalog(models_dir)
    models, default = catalog.list_models()
    assert default == "DreamShaper_8_pruned.safetensors"
    by_name = {model.name: model for model in models}
    dream = by_name["DreamShaper_8_pruned.safetensors"]
    assert dream.display_name == "DreamShaper 8"
    assert dream.recommended and dream.is_default
    assert dream.description and "licença" not in dream.description.lower()
    assert dream.license == "CreativeML OpenRAIL-M"
    realistic = by_name["Realistic_Vision_V6.0_NV_B1_fp16.safetensors"]
    assert realistic.recommended and not realistic.is_default
    base = by_name["v1-5-pruned-emaonly.safetensors"]
    assert base.display_name == "Stable Diffusion 1.5 (base)"
    assert not base.recommended
    assert models[0].name == default

    vaes = catalog.list_vaes()
    assert [item.name for item in vaes] == [
        "vae-ft-mse-840000-ema-pruned.safetensors",
        "custom-vae.pt",
    ]
    assert vaes[0].recommended
    assert catalog.default_vae() == "vae-ft-mse-840000-ema-pruned.safetensors"
    assert catalog.resolve_vae("auto") == "vae-ft-mse-840000-ema-pruned.safetensors"
    assert catalog.resolve_vae("") == "vae-ft-mse-840000-ema-pruned.safetensors"
    assert catalog.resolve_vae("embedded") == EMBEDDED_VAE
    assert catalog.resolve_vae("custom-vae.pt") == "custom-vae.pt"
    with pytest.raises(UnknownAssetError):
        catalog.resolve_vae("nao-existe.safetensors")

    upscalers = catalog.list_upscalers()
    assert [item.name for item in upscalers] == ["RealESRGAN_x4plus.pth", "custom_up.pth"]
    assert catalog.default_upscaler() == "RealESRGAN_x4plus.pth"
    assert catalog.resolve_upscaler(None) == "RealESRGAN_x4plus.pth"
    assert catalog.resolve_upscaler("custom_up.pth") == "custom_up.pth"
    with pytest.raises(UnknownAssetError):
        catalog.resolve_upscaler("nao-existe.pth")

    loras = catalog.list_loras()
    assert [item.name for item in loras] == ["style/detail.safetensors"]
    catalog.validate_loras(["style/detail.safetensors"])
    catalog.validate_loras([])
    with pytest.raises(UnknownAssetError) as exc_info:
        catalog.validate_loras(["style/detail.safetensors", "missing.safetensors"])
    assert "missing.safetensors" in str(exc_info.value)

    with pytest.raises(UnknownModelError):
        catalog.resolve("nao-existe.safetensors")


def test_catalog_assets_absent_fallbacks(tmp_path: Path) -> None:
    models_dir = tmp_path / "models" / "checkpoints"
    models_dir.mkdir(parents=True)
    (models_dir / "v1-5-pruned-emaonly.safetensors").write_bytes(b"sd15")
    catalog = ModelCatalog(models_dir)
    assert catalog.list_vaes() == []
    assert catalog.default_vae() is None
    assert catalog.resolve_vae("auto") == EMBEDDED_VAE
    assert catalog.default_upscaler() is None
    with pytest.raises(AssetNotInstalledError):
        catalog.resolve_upscaler(None)
    with pytest.raises(UnknownAssetError):
        catalog.resolve_vae("missing.safetensors")
    with pytest.raises(UnknownAssetError):
        catalog.validate_loras(["missing.safetensors"])


def test_workflow_quality_nodes_and_version() -> None:
    assert WORKFLOW_VERSION == "sd15_txt2img@4"
    spec = make_spec(
        vae="vae-ft-mse-840000-ema-pruned.safetensors",
        clip_skip=2,
        loras=(
            LoraConfig(name="a.safetensors", strength_model=0.7, strength_clip=0.6),
            LoraConfig(name="b.safetensors", strength_model=1.0, strength_clip=0.5),
        ),
        hires_fix=True,
        hires_scale=1.5,
        hires_denoise=0.45,
        hires_steps=12,
        hires_mode="latent",
        upscale_factor=2,
        upscaler="RealESRGAN_x4plus.pth",
    )
    graph = build_txt2img_sd15(spec)

    assert graph[NODE_VAE]["class_type"] == "VAELoader"
    assert graph[NODE_VAE]["inputs"] == {
        "vae_name": "vae-ft-mse-840000-ema-pruned.safetensors"
    }
    assert graph[NODE_CLIP_SKIP]["inputs"] == {
        "clip": [NODE_CHECKPOINT, 1],
        "stop_at_clip_layer": -2,
    }

    first_lora = lora_node_id(0)
    second_lora = lora_node_id(1)
    assert (first_lora, second_lora) == ("10", "11")
    assert graph[first_lora]["class_type"] == "LoraLoader"
    assert graph[first_lora]["inputs"]["model"] == [NODE_CHECKPOINT, 0]
    assert graph[first_lora]["inputs"]["clip"] == [NODE_CLIP_SKIP, 0]
    assert graph[first_lora]["inputs"]["lora_name"] == "a.safetensors"
    assert graph[first_lora]["inputs"]["strength_model"] == 0.7
    assert graph[first_lora]["inputs"]["strength_clip"] == 0.6
    assert graph[second_lora]["inputs"]["model"] == [first_lora, 0]
    assert graph[second_lora]["inputs"]["clip"] == [first_lora, 1]
    assert graph[NODE_POSITIVE]["inputs"]["clip"] == [second_lora, 1]

    base_sampler = graph[NODE_SAMPLER]["inputs"]
    assert base_sampler["model"] == [second_lora, 0]
    assert base_sampler["sampler_name"] == "dpmpp_2m"
    assert base_sampler["scheduler"] == "karras"

    assert graph[NODE_HIRES_UPSCALE]["class_type"] == "LatentUpscale"
    assert graph[NODE_HIRES_UPSCALE]["inputs"]["samples"] == [NODE_SAMPLER, 0]
    assert graph[NODE_HIRES_UPSCALE]["inputs"]["upscale_method"] == "bislerp"
    assert graph[NODE_HIRES_UPSCALE]["inputs"]["width"] == 768
    assert graph[NODE_HIRES_UPSCALE]["inputs"]["height"] == 1152
    hires_sampler = graph[NODE_HIRES_SAMPLER]["inputs"]
    assert hires_sampler["latent_image"] == [NODE_HIRES_UPSCALE, 0]
    assert hires_sampler["steps"] == 12
    assert hires_sampler["denoise"] == 0.45
    assert hires_sampler["model"] == [second_lora, 0]

    # 768x1152 (> 0,8 MP) ativa automaticamente VAEDecodeTiled para evitar picos de RAM/VRAM.
    assert graph[NODE_DECODE]["class_type"] == "VAEDecodeTiled"
    assert graph[NODE_DECODE]["inputs"] == {
        "samples": [NODE_HIRES_SAMPLER, 0],
        "vae": [NODE_VAE, 0],
        "tile_size": 512,
        "overlap": 64,
        "temporal_size": 64,
        "temporal_overlap": 8,
    }
    assert graph[NODE_UPSCALE_MODEL]["inputs"] == {"model_name": "RealESRGAN_x4plus.pth"}
    assert graph[NODE_UPSCALE_IMAGE]["inputs"] == {
        "upscale_model": [NODE_UPSCALE_MODEL, 0],
        "image": [NODE_DECODE, 0],
    }
    assert graph[NODE_UPSCALE_SCALE]["class_type"] == "ImageScale"
    assert graph[NODE_UPSCALE_SCALE]["inputs"]["image"] == [NODE_UPSCALE_IMAGE, 0]
    assert graph[NODE_UPSCALE_SCALE]["inputs"]["upscale_method"] == "lanczos"
    assert graph[NODE_UPSCALE_SCALE]["inputs"]["width"] == 1360
    assert graph[NODE_UPSCALE_SCALE]["inputs"]["height"] == 2048
    assert graph[NODE_SAVE]["inputs"]["images"] == [NODE_UPSCALE_SCALE, 0]
    assert graph[NODE_SAVE]["inputs"]["filename_prefix"] == "shadow_12345678_01"


def test_workflow_upscale_without_model_and_embedded_defaults() -> None:
    graph = build_txt2img_sd15(make_spec())
    assert NODE_VAE not in graph
    assert NODE_CLIP_SKIP not in graph
    assert NODE_HIRES_UPSCALE not in graph
    assert NODE_UPSCALE_MODEL not in graph
    assert graph[NODE_DECODE]["inputs"]["vae"] == [NODE_CHECKPOINT, 2]
    with pytest.raises(AssetNotInstalledError):
        build_txt2img_sd15(make_spec(upscale_factor=2, upscaler=None))
