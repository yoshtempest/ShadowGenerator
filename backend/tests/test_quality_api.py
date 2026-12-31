from __future__ import annotations

import asyncio
import io
import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from PIL import Image as PILImage

from app.config import Settings
from app.engine.base import GenerationSpec, LoraConfig
from app.engine.comfy_client import ComfyClient
from app.engine.comfy_engine import ComfyEngine
from app.engine.workflows.sd15_txt2img import NODE_HIRES_SAMPLER, NODE_SAMPLER
from tests.conftest import FakeEngine, app_client, make_png_bytes, wait_for_generation


def install_quality_assets(tmp_path: Path) -> None:
    vae_dir = tmp_path / "vae"
    vae_dir.mkdir(exist_ok=True)
    (vae_dir / "vae-ft-mse-840000-ema-pruned.safetensors").write_bytes(b"vae")
    upscale_dir = tmp_path / "upscale_models"
    upscale_dir.mkdir(exist_ok=True)
    (upscale_dir / "RealESRGAN_x4plus.pth").write_bytes(b"upscaler")
    lora_dir = tmp_path / "loras"
    lora_dir.mkdir(exist_ok=True)
    (lora_dir / "style.safetensors").write_bytes(b"lora")


QUALITY_PAYLOAD: dict[str, Any] = {
    "prompt": "medieval warrior",
    "negative_prompt": "low quality, blurry",
    "width": 512,
    "height": 768,
    "count": 1,
    "seed": 42,
    "steps": 4,
    "cfg": 7.0,
    "sampler": "dpmpp_2m_sde",
    "scheduler": "exponential",
    "clip_skip": 2,
    "style": "fantasy",
    "vae": "auto",
    "hires_fix": True,
    "hires_scale": 1.5,
    "hires_denoise": 0.5,
    "hires_steps": 3,
    "upscale_factor": 2,
    "loras": [
        {"name": "style.safetensors", "strength_model": 0.7, "strength_clip": 0.6}
    ],
}


async def test_generation_persists_quality_params_and_png_metadata(
    settings: Settings, tmp_path: Path
) -> None:
    install_quality_assets(tmp_path)
    engine = FakeEngine()
    async with app_client(settings, engine) as (client, _engine, _state):
        models = (await client.get("/api/models")).json()
        assert models["default_vae"] == "vae-ft-mse-840000-ema-pruned.safetensors"
        assert models["default_upscaler"] == "RealESRGAN_x4plus.pth"
        assert [item["name"] for item in models["vaes"]] == [
            "vae-ft-mse-840000-ema-pruned.safetensors"
        ]
        assert [item["name"] for item in models["upscalers"]] == ["RealESRGAN_x4plus.pth"]
        assert [item["name"] for item in models["loras"]] == ["style.safetensors"]
        assert any(item["id"] == "fantasy" for item in models["styles"])

        response = await client.post("/api/generations", json=QUALITY_PAYLOAD)
        assert response.status_code == 202
        created = response.json()
        assert created["original_prompt"] == "medieval warrior"
        assert created["prompt"].startswith("medieval warrior, ")
        assert "epic fantasy concept art" in created["prompt"]
        assert created["original_negative_prompt"] == "low quality, blurry"
        assert "photo" in created["negative_prompt"]
        assert created["style"] == "fantasy"
        assert created["clip_skip"] == 2
        assert created["vae"] == "vae-ft-mse-840000-ema-pruned.safetensors"
        assert created["hires_fix"] is True
        assert created["hires_scale"] == 1.5
        assert created["hires_denoise"] == 0.5
        assert created["hires_steps"] == 3
        assert created["upscale_factor"] == 2
        assert created["upscaler"] == "RealESRGAN_x4plus.pth"
        assert created["loras"] == [
            {"name": "style.safetensors", "strength_model": 0.7, "strength_clip": 0.6}
        ]
        assert (created["output_width"], created["output_height"]) == (1024, 1536)
        assert created["total_steps"] == 7

        completed = await wait_for_generation(client, created["id"])
        assert completed["status"] == "completed"
        assert completed["current_step"] == completed["total_steps"] == 7
        assert completed["progress"] == 100.0

        call = engine.calls[0]
        assert call.prompt == created["prompt"]
        assert call.negative_prompt == created["negative_prompt"]
        assert call.sampler == "dpmpp_2m_sde"
        assert call.scheduler == "exponential"
        assert call.clip_skip == 2
        assert call.vae == "vae-ft-mse-840000-ema-pruned.safetensors"
        assert call.hires_fix is True
        assert call.hires_steps == 3
        assert call.hires_denoise == 0.5
        assert call.upscale_factor == 2
        assert call.upscaler == "RealESRGAN_x4plus.pth"
        assert call.loras == (
            LoraConfig(name="style.safetensors", strength_model=0.7, strength_clip=0.6),
        )

        image = completed["images"][0]
        assert image["original_prompt"] == "medieval warrior"
        assert image["style"] == "fantasy"
        assert image["loras"] == created["loras"]
        assert image["base_width"] == 512 and image["base_height"] == 768

        downloaded = await client.get(image["download_url"])
        assert downloaded.status_code == 200
        with PILImage.open(io.BytesIO(downloaded.content)) as opened:
            text = getattr(opened, "text", {}) or opened.info
            stored = json.loads(text["shadowgenerator"])
            assert stored["software"] == "ShadowGenerator"
            assert stored["style"] == "fantasy"
            assert stored["original_prompt"] == "medieval warrior"
            assert stored["vae"] == "vae-ft-mse-840000-ema-pruned.safetensors"
            assert stored["clip_skip"] == 2
            assert stored["hires_fix"] is True
            assert stored["upscale_factor"] == 2
            assert stored["upscaler"] == "RealESRGAN_x4plus.pth"
            assert stored["loras"][0]["name"] == "style.safetensors"
            assert (stored["output_width"], stored["output_height"]) == (1024, 1536)
            assert "Steps: 4" in text["parameters"]
            assert "Sampler: dpmpp_2m_sde" in text["parameters"]


async def test_generation_asset_errors_return_422(settings: Settings, tmp_path: Path) -> None:
    install_quality_assets(tmp_path)
    async with app_client(settings) as (client, _engine, _state):
        cases = [
            ({"vae": "missing-vae.safetensors"}, "VAE"),
            ({"upscaler": "missing-upscaler.pth"}, "upscaler"),
            ({"loras": [{"name": "missing-lora.safetensors"}]}, "LoRA"),
        ]
        for overrides, fragment in cases:
            response = await client.post(
                "/api/generations", json={**QUALITY_PAYLOAD, **overrides}
            )
            assert response.status_code == 422, response.text
            assert fragment.lower() in response.json()["detail"].lower()


async def test_explicit_missing_upscaler_returns_422(settings: Settings, tmp_path: Path) -> None:
    install_quality_assets(tmp_path)
    async with app_client(settings) as (client, _engine, _state):
        response = await client.post(
            "/api/generations",
            json={**QUALITY_PAYLOAD, "upscaler": "missing-upscaler.pth"},
        )
        assert response.status_code == 422
        assert "upscaler" in response.json()["detail"].lower()


async def test_missing_upscaler_asset_returns_422(settings: Settings, tmp_path: Path) -> None:
    async with app_client(settings) as (client, _engine, _state):
        response = await client.post("/api/generations", json=QUALITY_PAYLOAD)
        assert response.status_code == 422
        assert "upscale" in response.json()["detail"].lower()


@pytest.mark.parametrize(
    ("overrides", "fragment"),
    [
        ({"sampler": "invalido"}, "Amostrador"),
        ({"scheduler": "invalido"}, "Agendador"),
        ({"clip_skip": 5}, "Clip Skip"),
        ({"style": "inexistente"}, "Estilo desconhecido"),
        ({"hires_scale": 3}, "escala do Hires"),
        ({"hires_denoise": 0.9}, "denoise do Hires"),
        ({"hires_steps": 0}, "passos do Hires"),
        ({"upscale_factor": 3}, "fator de upscale"),
        ({"loras": [{"name": "x", "strength_model": 2}]}, "força do LoRA"),
        (
            {
                "loras": [
                    {"name": "a"},
                    {"name": "b"},
                    {"name": "c"},
                    {"name": "d"},
                ]
            },
            "no máximo 3",
        ),
        ({"loras": [{"name": "a"}, {"name": "a"}]}, "Não repita"),
        (
            {"width": 1024, "height": 1024, "hires_fix": True, "hires_scale": 2},
            "limites de difusão",
        ),
    ],
)
async def test_quality_validation_errors(
    settings: Settings, overrides: dict[str, Any], fragment: str
) -> None:
    async with app_client(settings) as (client, _engine, _state):
        response = await client.post(
            "/api/generations", json={**QUALITY_PAYLOAD, **overrides}
        )
        assert response.status_code == 422
        assert fragment.lower() in response.json()["detail"].lower()


def test_comfy_engine_combines_hires_progress_and_metadata(tmp_path: Path) -> None:
    settings = Settings(
        _env_file=None,
        data_dir=tmp_path / "data",
        comfyui_url="http://comfy.test:8188",
        comfyui_dir=tmp_path / "comfy",
        engine_poll_interval_seconds=0.01,
        generation_timeout_seconds=2.0,
        static_dir=tmp_path / "dist",
    )
    png = make_png_bytes(16, 16)
    submitted: dict[str, Any] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/prompt":
            submitted.update(json.loads(request.content))
            return httpx.Response(200, json={"prompt_id": "p-hires"})
        if request.url.path == "/api/history/p-hires":
            return httpx.Response(
                200,
                json={
                    "p-hires": {
                        "outputs": {
                            "7": {
                                "images": [
                                    {"filename": "out.png", "subfolder": "", "type": "output"}
                                ]
                            }
                        },
                        "status": {"status_str": "success", "completed": True, "messages": []},
                    }
                },
            )
        if request.url.path == "/api/view":
            return httpx.Response(200, content=png)
        return httpx.Response(404)

    async def run() -> tuple[list[tuple[int, int]], dict[str, Any]]:
        client = ComfyClient(
            settings.comfyui_url, http_transport=httpx.MockTransport(handler)
        )
        engine = ComfyEngine(settings, client=client)
        spec = GenerationSpec(
            generation_id="abcdef12-0000-0000-0000-000000000000",
            image_index=0,
            mode="txt2img",
            prompt="warrior",
            negative_prompt="blurry",
            model="DreamShaper_8_pruned.safetensors",
            model_family="sd15",
            width=512,
            height=512,
            steps=4,
            cfg=7.0,
            seed=7,
            sampler="dpmpp_2m",
            scheduler="karras",
            clip_skip=2,
            vae="vae.safetensors",
            loras=(LoraConfig(name="style.safetensors", strength_model=0.7, strength_clip=0.6),),
            hires_fix=True,
            hires_steps=5,
            upscale_factor=2,
            upscaler="RealESRGAN_x4plus.pth",
        )
        progress: list[tuple[int, int]] = []

        async def on_progress(value: int, maximum: int) -> None:
            progress.append((value, maximum))

        original_submit = client.submit

        async def submit_with_progress(workflow: dict[str, Any]) -> str:
            prompt_id = await original_submit(workflow)
            assert engine._combined_progress(spec, prompt_id) is None
            client._handle_ws_message(
                json.dumps(
                    {
                        "type": "progress",
                        "data": {
                            "value": 2,
                            "max": 4,
                            "node": NODE_SAMPLER,
                            "prompt_id": prompt_id,
                        },
                    }
                )
            )
            assert engine._combined_progress(spec, prompt_id) == (2, 9)
            client._handle_ws_message(
                json.dumps(
                    {
                        "type": "progress",
                        "data": {
                            "value": 3,
                            "max": 5,
                            "node": NODE_HIRES_SAMPLER,
                            "prompt_id": prompt_id,
                        },
                    }
                )
            )
            assert engine._combined_progress(spec, prompt_id) == (7, 9)
            return prompt_id

        client.submit = submit_with_progress  # type: ignore[method-assign]
        await engine.start()
        try:
            result = await engine.generate(spec, on_progress=on_progress)
        finally:
            await engine.close()
        return progress, result.meta

    progress, meta = asyncio.run(run())
    assert (7, 9) in progress
    assert progress[-1] == (9, 9)
    graph = submitted["prompt"]
    assert "8" in graph and graph["8"]["class_type"] == "VAELoader"
    assert "9" in graph and graph["9"]["class_type"] == "CLIPSetLastLayer"
    assert "10" in graph and graph["10"]["class_type"] == "LoraLoader"
    assert "14" in graph and graph["14"]["class_type"] == "KSampler"
    assert "17" in graph and graph["17"]["class_type"] == "ImageScale"
    assert meta["vae"] == "vae.safetensors"
    assert meta["clip_skip"] == 2
    assert meta["hires_fix"] is True
    assert meta["upscale_factor"] == 2
    assert meta["upscaler"] == "RealESRGAN_x4plus.pth"
    assert meta["loras"] == [
        {"name": "style.safetensors", "strength_model": 0.7, "strength_clip": 0.6}
    ]
    assert meta["workflow_version"] == "sd15_txt2img@4"
