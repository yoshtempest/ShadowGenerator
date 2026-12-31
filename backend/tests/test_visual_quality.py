"""Testes de qualidade visual: pixel-space Hires, FreeU/PAG, SDXL, HD upscale e img2img."""

from __future__ import annotations

import io
from pathlib import Path
from typing import Any

from PIL import Image as PILImage

from app.config import Settings
from app.constants import EMBEDDED_VAE
from app.engine.base import GenerationSpec
from app.engine.workflows.image_upscale import build_image_upscale
from app.engine.workflows.sd15_txt2img import (
    NODE_DECODE,
    NODE_FREEU,
    NODE_HIRES_BASE_DECODE,
    NODE_HIRES_ENCODE,
    NODE_HIRES_SAMPLER,
    NODE_HIRES_UPSCALE,
    NODE_HIRES_UPSCALE_IMAGE,
    NODE_HIRES_UPSCALE_MODEL,
    NODE_HIRES_UPSCALE_SCALE,
    NODE_IMG2IMG_ENCODE,
    NODE_LOAD_IMAGE,
    NODE_PAG,
    NODE_POSITIVE,
    NODE_RESCALE_CFG,
    NODE_SAMPLER,
    NODE_SAVE,
    NODE_UPSCALE_IMAGE,
    NODE_UPSCALE_SCALE,
    build_txt2img_sd15,
)
from app.engine.workflows.sdxl_txt2img import build_txt2img_sdxl
from app.services.models import ModelCatalog
from app.services.storage import ImageStorage
from tests.conftest import FakeEngine, app_client, wait_for_generation


def _spec(**overrides: Any) -> GenerationSpec:
    defaults = {
        "generation_id": "12345678-0000-0000-0000-000000000000",
        "image_index": 0,
        "mode": "txt2img",
        "prompt": "medieval warrior",
        "negative_prompt": "blurry",
        "model": "DreamShaper_8_pruned.safetensors",
        "model_family": "sd15",
        "width": 512,
        "height": 512,
        "steps": 20,
        "cfg": 7.0,
        "seed": 42,
        "sampler": "dpmpp_2m",
        "scheduler": "karras",
    }
    defaults.update(overrides)
    return GenerationSpec(**defaults)


def test_pixel_space_hires_workflow_nodes() -> None:
    graph = build_txt2img_sd15(
        _spec(
            hires_fix=True,
            hires_mode="pixel",
            hires_scale=1.5,
            hires_denoise=0.38,
            hires_steps=12,
            hires_upscaler="RealESRGAN_x2plus.pth",
        )
    )
    assert NODE_HIRES_UPSCALE not in graph
    assert graph[NODE_HIRES_BASE_DECODE]["class_type"] == "VAEDecode"
    assert graph[NODE_HIRES_UPSCALE_MODEL]["inputs"]["model_name"] == "RealESRGAN_x2plus.pth"
    assert graph[NODE_HIRES_UPSCALE_IMAGE]["class_type"] == "ImageUpscaleWithModel"
    assert graph[NODE_HIRES_UPSCALE_SCALE]["inputs"]["width"] == 768
    assert graph[NODE_HIRES_UPSCALE_SCALE]["inputs"]["height"] == 768
    assert graph[NODE_HIRES_ENCODE]["class_type"] == "VAEEncodeTiled"
    assert graph[NODE_HIRES_ENCODE]["inputs"]["tile_size"] == 512
    assert graph[NODE_HIRES_SAMPLER]["inputs"]["latent_image"] == [NODE_HIRES_ENCODE, 0]
    assert graph[NODE_HIRES_SAMPLER]["inputs"]["denoise"] == 0.38


def test_detail_enhance_subtle_and_strong_nodes() -> None:
    subtle = build_txt2img_sd15(_spec(detail_enhance="subtle"))
    assert subtle[NODE_FREEU]["class_type"] == "FreeU_V2"
    assert NODE_PAG not in subtle
    assert subtle[NODE_RESCALE_CFG]["class_type"] == "RescaleCFG"
    assert subtle[NODE_SAMPLER]["inputs"]["model"] == [NODE_RESCALE_CFG, 0]

    strong = build_txt2img_sd15(_spec(detail_enhance="strong"))
    assert strong[NODE_FREEU]["class_type"] == "FreeU_V2"
    assert strong[NODE_PAG]["class_type"] == "PerturbedAttentionGuidance"
    assert strong[NODE_PAG]["inputs"]["model"] == [NODE_FREEU, 0]
    assert strong[NODE_RESCALE_CFG]["inputs"]["model"] == [NODE_PAG, 0]
    assert strong[NODE_SAMPLER]["inputs"]["model"] == [NODE_RESCALE_CFG, 0]


def test_sdxl_workflow_uses_clip_sdxl_and_forced_tiled_vae() -> None:
    graph = build_txt2img_sdxl(
        _spec(
            model="RealVisXL_V4.0_Lightning.safetensors",
            model_family="sdxl",
            width=1024,
            height=1024,
            steps=6,
            cfg=2.0,
            detail_enhance="subtle",
            tiled_vae=False,
        )
    )
    assert graph[NODE_POSITIVE]["class_type"] == "CLIPTextEncodeSDXL"
    assert graph[NODE_POSITIVE]["inputs"]["width"] == 1024
    assert graph[NODE_POSITIVE]["inputs"]["text_g"] == "medieval warrior"
    assert graph[NODE_DECODE]["class_type"] == "VAEDecodeTiled"
    assert graph[NODE_FREEU]["class_type"] == "FreeU_V2"
    assert graph[NODE_SAVE]["inputs"]["images"] == [NODE_DECODE, 0]


def test_image_upscale_workflow_pure_and_refined() -> None:
    pure = build_image_upscale(
        _spec(
            mode="upscale",
            width=768,
            height=768,
            upscale_factor=2,
            upscaler="RealESRGAN_x2plus.pth",
            source_image_name="shadow_src.png",
            refine=False,
        )
    )
    assert pure[NODE_LOAD_IMAGE]["inputs"]["image"] == "shadow_src.png"
    assert pure[NODE_UPSCALE_IMAGE]["class_type"] == "ImageUpscaleWithModel"
    assert pure[NODE_UPSCALE_SCALE]["inputs"]["width"] == 1536
    assert pure[NODE_SAVE]["inputs"]["images"] == [NODE_UPSCALE_SCALE, 0]
    assert NODE_HIRES_SAMPLER not in pure

    refined = build_image_upscale(
        _spec(
            mode="upscale",
            width=768,
            height=768,
            upscale_factor=2,
            upscaler="RealESRGAN_x2plus.pth",
            source_image_name="shadow_src.png",
            refine=True,
            denoise=0.28,
            steps=10,
        )
    )
    assert refined[NODE_HIRES_ENCODE]["class_type"] == "VAEEncodeTiled"
    assert refined[NODE_HIRES_SAMPLER]["inputs"]["denoise"] == 0.28
    assert refined[NODE_HIRES_SAMPLER]["inputs"]["steps"] == 10
    assert refined[NODE_DECODE]["class_type"] == "VAEDecodeTiled"
    assert refined[NODE_SAVE]["inputs"]["images"] == [NODE_DECODE, 0]


def test_img2img_workflow_uses_load_image_and_encode_tiled() -> None:
    graph = build_txt2img_sd15(
        _spec(
            mode="img2img",
            source_image_name="src.png",
            denoise=0.35,
            steps=16,
        )
    )
    assert graph[NODE_LOAD_IMAGE]["inputs"]["image"] == "src.png"
    assert graph[NODE_IMG2IMG_ENCODE]["class_type"] == "VAEEncodeTiled"
    assert graph[NODE_SAMPLER]["inputs"]["latent_image"] == [NODE_IMG2IMG_ENCODE, 0]
    assert graph[NODE_SAMPLER]["inputs"]["denoise"] == 0.35


def test_catalog_style_upscaler_embeddings_and_sdxl_vae_safety(tmp_path: Path) -> None:
    ckpt_dir = tmp_path / "models" / "checkpoints"
    ckpt_dir.mkdir(parents=True)
    (ckpt_dir / "DreamShaper_8_pruned.safetensors").write_bytes(b"sd15")
    (ckpt_dir / "RealVisXL_V4.0_Lightning.safetensors").write_bytes(b"sdxl")

    vae_dir = tmp_path / "models" / "vae"
    vae_dir.mkdir()
    (vae_dir / "vae-ft-mse-840000-ema-pruned.safetensors").write_bytes(b"sd15-vae")

    up_dir = tmp_path / "models" / "upscale_models"
    up_dir.mkdir()
    (up_dir / "RealESRGAN_x4plus.pth").write_bytes(b"x4")
    (up_dir / "RealESRGAN_x2plus.pth").write_bytes(b"x2")
    (up_dir / "RealESRGAN_x4plus_anime_6B.pth").write_bytes(b"anime")
    (up_dir / "4x-UltraSharp.pth").write_bytes(b"ultra")

    emb_dir = tmp_path / "models" / "embeddings"
    emb_dir.mkdir()
    (emb_dir / "FastNegativeV2.pt").write_bytes(b"emb")

    catalog = ModelCatalog(ckpt_dir)
    models, _ = catalog.list_models()
    by_name = {m.name: m for m in models}
    assert by_name["RealVisXL_V4.0_Lightning.safetensors"].is_fast_model is True
    assert by_name["DreamShaper_8_pruned.safetensors"].is_fast_model is False

    # SDXL auto-VAE NÃO aplica o VAE SD 1.5 (cai para embutido se não houver VAE SDXL).
    assert catalog.resolve_vae("auto", model_family="sd15") == (
        "vae-ft-mse-840000-ema-pruned.safetensors"
    )
    assert catalog.resolve_vae("auto", model_family="sdxl") == EMBEDDED_VAE

    # Seleção automática de upscaler por estilo.
    assert catalog.default_upscaler(style="anime") == "RealESRGAN_x4plus_anime_6B.pth"
    assert catalog.default_upscaler(style="fantasy") == "4x-UltraSharp.pth"
    assert catalog.default_upscaler(style="realistic") == "RealESRGAN_x2plus.pth"

    # Embeddings escaneados.
    embeddings = catalog.list_embeddings()
    assert [e.name for e in embeddings] == ["FastNegativeV2.pt"]


def test_storage_subtle_sharpen_preserves_dimensions(tmp_path: Path) -> None:
    settings = Settings(_env_file=None, data_dir=tmp_path / "data", static_dir=tmp_path / "dist")
    settings.ensure_directories()
    storage = ImageStorage(settings)
    img = PILImage.new("RGB", (128, 128), (40, 40, 40))
    for x in range(64, 128):
        for y in range(128):
            img.putpixel((x, y), (200, 200, 200))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    raw = buf.getvalue()

    stored = storage.save("sharp-1", raw, {"prompt": "test"}, sharpen=True)
    assert (stored.width, stored.height) == (128, 128)
    with PILImage.open(settings.images_dir / stored.filename) as out:
        assert out.size == (128, 128)


async def test_api_on_demand_upscale_and_img2img_flow(settings: Settings, tmp_path: Path) -> None:
    up_dir = tmp_path / "upscale_models"
    up_dir.mkdir(exist_ok=True)
    (up_dir / "RealESRGAN_x2plus.pth").write_bytes(b"upscaler")

    engine = FakeEngine()
    async with app_client(settings, engine) as (client, _engine, _state):
        # 1. Gera imagem base com pixel-space Hires e detail_enhance="subtle".
        base_resp = await client.post(
            "/api/generations",
            json={
                "prompt": "medieval castle at sunset",
                "width": 512,
                "height": 512,
                "steps": 4,
                "cfg": 7.0,
                "hires_fix": True,
                "hires_steps": 3,
                "hires_mode": "auto",
                "detail_enhance": "subtle",
                "sharpen": True,
            },
        )
        assert base_resp.status_code == 202, base_resp.text
        base_gen = await wait_for_generation(client, base_resp.json()["id"])
        assert base_gen["status"] == "completed"
        assert base_gen["hires_mode"] == "pixel"
        assert base_gen["detail_enhance"] == "subtle"
        assert base_gen["sharpen"] is True
        base_image = base_gen["images"][0]

        # 2. Aprimorar HD (2x) sob demanda a partir da imagem gerada.
        up_resp = await client.post(
            f"/api/images/{base_image['id']}/upscale",
            json={"upscale_factor": 2, "refine": False, "sharpen": True},
        )
        assert up_resp.status_code == 202, up_resp.text
        up_gen = await wait_for_generation(client, up_resp.json()["id"])
        assert up_gen["status"] == "completed"
        assert up_gen["mode"] == "upscale"
        assert up_gen["source_image_id"] == base_image["id"]
        assert up_gen["source_image_url"] == f"/api/images/{base_image['id']}/file"
        assert up_gen["images"][0]["source_image_id"] == base_image["id"]

        # 3. Refino img2img usando a imagem base.
        i2i_resp = await client.post(
            "/api/generations",
            json={
                "mode": "img2img",
                "source_image_id": base_image["id"],
                "denoise": 0.35,
                "prompt": "medieval castle at sunset, golden hour",
                "width": 512,
                "height": 512,
                "steps": 4,
                "cfg": 7.0,
            },
        )
        assert i2i_resp.status_code == 202, i2i_resp.text
        i2i_gen = await wait_for_generation(client, i2i_resp.json()["id"])
        assert i2i_gen["status"] == "completed"
        assert i2i_gen["mode"] == "img2img"
        assert i2i_gen["source_image_id"] == base_image["id"]
        assert engine.calls[-1].mode == "img2img"
        assert engine.calls[-1].denoise == 0.35


async def test_sdxl_low_profile_blocks_hires_and_upscale(settings: Settings) -> None:
    async with app_client(settings) as (client, _engine, _state):
        blocked = await client.post(
            "/api/generations",
            json={
                "prompt": "portrait",
                "model": "sdxl_model.safetensors",
                "width": 768,
                "height": 768,
                "steps": 6,
                "cfg": 2.0,
                "hires_fix": True,
            },
        )
        assert blocked.status_code == 422
        assert "sdxl" in blocked.json()["detail"].lower()

        allowed = await client.post(
            "/api/generations",
            json={
                "prompt": "portrait",
                "model": "sdxl_model.safetensors",
                "width": 1024,
                "height": 1024,
                "steps": 6,
                "cfg": 2.0,
                "hires_fix": False,
            },
        )
        assert allowed.status_code == 202
