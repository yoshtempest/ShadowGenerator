"""Testes de desempenho, estabilidade, histerese, estágios e limites combinados."""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from app.config import Settings
from app.db_models import Generation
from app.domain import GenerationStage, GenerationStatus
from app.engine.base import GenerationSpec
from app.engine.comfy_client import ComfyClient
from app.engine.comfy_engine import ComfyEngine, humanize_comfy_error
from app.engine.workflows.sd15_txt2img import NODE_DECODE, build_txt2img_sd15
from app.exceptions import EngineGenerationError
from app.main import create_app
from app.quality import (
    LOW_MEMORY_LIMITS,
    estimate_generation_cost,
    should_use_tiled_vae,
)
from app.state import AppState
from app.styles import clean_prompt, compose_prompt
from app.system_info import resolve_memory_profile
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


def test_memory_profile_auto_detection() -> None:
    assert resolve_memory_profile("auto", ram_total_mb=8192, vram_total_mb=6144) == "low"
    assert resolve_memory_profile("auto", ram_total_mb=16384, vram_total_mb=6144) == "low"
    assert resolve_memory_profile("auto", ram_total_mb=32768, vram_total_mb=12288) == "balanced"
    assert (
        resolve_memory_profile(
            "balanced", low_memory_override=True, ram_total_mb=32768, vram_total_mb=16384
        )
        == "low"
    )
    assert resolve_memory_profile("balanced", ram_total_mb=8192, vram_total_mb=6144) == "balanced"


def test_tiled_vae_threshold_and_workflow_node() -> None:
    assert should_use_tiled_vae(512, 512, ram_available_mb=4096) is False
    assert should_use_tiled_vae(512, 512, ram_available_mb=1500) is True
    assert should_use_tiled_vae(768, 1152, ram_available_mb=8192) is True
    assert should_use_tiled_vae(512, 512, force=True) is True

    small_graph = build_txt2img_sd15(_spec(width=512, height=512, hires_fix=False, tiled_vae=False))
    assert small_graph[NODE_DECODE]["class_type"] == "VAEDecode"

    forced_tiled = build_txt2img_sd15(_spec(width=512, height=512, hires_fix=False, tiled_vae=True))
    assert forced_tiled[NODE_DECODE]["class_type"] == "VAEDecodeTiled"
    assert forced_tiled[NODE_DECODE]["inputs"]["tile_size"] == 512
    assert forced_tiled[NODE_DECODE]["inputs"]["overlap"] == 64
    assert forced_tiled[NODE_DECODE]["inputs"]["temporal_size"] == 64
    assert forced_tiled[NODE_DECODE]["inputs"]["temporal_overlap"] == 8


def test_prompt_cleanup_and_style_deduplication() -> None:
    cleaned = clean_prompt("warrior, 4K, masterpiece, 8K resolution, masterpiece, sharp focus")
    assert cleaned == "warrior, 4K, masterpiece, sharp focus"

    # Não duplica termos do estilo anime já presentes no prompt.
    composed = compose_prompt(
        "cyberpunk heroine, anime key visual, clean line art, neon street",
        "anime",
    )
    assert composed.lower().count("anime key visual") == 1
    assert composed.lower().count("clean line art") == 1
    assert "vibrant colors" in composed.lower()


def test_cost_estimator_distinguishes_fast_and_heavy() -> None:
    fast = estimate_generation_cost(
        width=512,
        height=512,
        steps=20,
        count=1,
        sampler="dpmpp_2m",
        hires_fix=False,
        hires_scale=1.5,
        hires_steps=12,
        upscale_factor=0,
        limits=LOW_MEMORY_LIMITS,
    )
    assert fast.risk == "fast"
    assert fast.estimated_seconds <= 40

    heavy = estimate_generation_cost(
        width=512,
        height=768,
        steps=25,
        count=1,
        sampler="dpmpp_2m_sde",
        hires_fix=True,
        hires_scale=1.5,
        hires_steps=15,
        upscale_factor=2,
        limits=LOW_MEMORY_LIMITS,
    )
    assert heavy.risk == "heavy"
    assert heavy.estimated_seconds > 120


@pytest.mark.parametrize(
    ("payload", "expected_fragment"),
    [
        # Cenário do incidente: 60+30 passos, CFG 20, Hires 2x em 512x768, upscale 2x.
        (
            {
                "prompt": "anime character",
                "width": 512,
                "height": 768,
                "steps": 60,
                "cfg": 20.0,
                "hires_fix": True,
                "hires_scale": 2.0,
                "hires_steps": 30,
                "upscale_factor": 2,
            },
            "cfg",
        ),
        # Orçamento combinado de passos (> 60 no schema, > 50 no perfil low).
        (
            {
                "prompt": "warrior",
                "width": 512,
                "height": 512,
                "steps": 35,
                "cfg": 7.0,
                "hires_fix": True,
                "hires_scale": 1.5,
                "hires_steps": 30,
            },
            "passos",
        ),
        # Passos base > 35 no perfil low.
        (
            {
                "prompt": "warrior",
                "width": 512,
                "height": 512,
                "steps": 40,
                "cfg": 7.0,
            },
            "máximo 35",
        ),
        # Passos Hires > 15 no perfil low.
        (
            {
                "prompt": "warrior",
                "width": 512,
                "height": 512,
                "steps": 20,
                "cfg": 7.0,
                "hires_fix": True,
                "hires_scale": 1.5,
                "hires_steps": 20,
            },
            "máximo 15",
        ),
        # Hires 2x em base 512x768 bloqueado por limite de difusão (1024x1536 > 1,5 MP).
        (
            {
                "prompt": "warrior",
                "width": 512,
                "height": 768,
                "steps": 20,
                "cfg": 7.0,
                "hires_fix": True,
                "hires_scale": 2.0,
                "hires_steps": 12,
            },
            "limites de difusão",
        ),
        # Hires 1,7x em base 512x768 bloqueado pelo perfil low (máx. 1,5x em base >= 512x768).
        (
            {
                "prompt": "warrior",
                "width": 512,
                "height": 768,
                "steps": 20,
                "cfg": 7.0,
                "hires_fix": True,
                "hires_scale": 1.7,
                "hires_steps": 12,
            },
            "máximo 1.5",
        ),
        # Hires 2x + upscale 2x bloqueado no perfil low (mesmo em 512x512).
        (
            {
                "prompt": "warrior",
                "width": 512,
                "height": 512,
                "steps": 20,
                "cfg": 7.0,
                "hires_fix": True,
                "hires_scale": 2.0,
                "hires_steps": 12,
                "upscale_factor": 2,
            },
            "não combine hires acima de 1,5",
        ),
        # Múltiplas imagens com Hires > 2 bloqueado no perfil low.
        (
            {
                "prompt": "warrior",
                "width": 512,
                "height": 512,
                "count": 3,
                "steps": 20,
                "cfg": 7.0,
                "hires_fix": True,
                "hires_scale": 1.5,
                "hires_steps": 12,
            },
            "máximo 2",
        ),
        # Múltiplas imagens com upscale > 1 bloqueado no perfil low.
        (
            {
                "prompt": "warrior",
                "width": 512,
                "height": 512,
                "count": 2,
                "steps": 20,
                "cfg": 7.0,
                "hires_fix": False,
                "upscale_factor": 2,
            },
            "máximo 1",
        ),
    ],
)
async def test_low_memory_profile_blocks_extreme_combinations(
    settings: Settings, payload: dict[str, Any], expected_fragment: str
) -> None:
    async with app_client(settings) as (client, _engine, _state):
        response = await client.post("/api/generations", json=payload)
        assert response.status_code == 422, response.text
        assert expected_fragment in response.json()["detail"].lower()


async def test_root_health_and_api_health_system_profile(settings: Settings) -> None:
    async with app_client(settings) as (client, _engine, _state):
        root_health = await client.get("/health")
        assert root_health.status_code == 200
        assert root_health.json()["status"] == "ok"

        api_health = (await client.get("/api/health")).json()
        assert api_health["system"]["profile"] == "low"
        assert api_health["system"]["limits"]["max_steps"] == 35
        assert api_health["system"]["limits"]["max_hires_steps"] == 15
        assert api_health["system"]["limits"]["max_cfg"] == 12.0
        assert api_health["system"]["limits"]["max_output_dimension"] == 1536


async def test_health_check_hysteresis_and_busy_state(settings: Settings) -> None:
    strict_settings = settings.model_copy(
        update={
            "engine_monitor_interval_seconds": 60.0,
            "engine_monitor_busy_interval_seconds": 60.0,
            "engine_offline_threshold": 3,
            "engine_busy_grace_seconds": 0.0,
        }
    )
    engine = FakeEngine(online=True)
    async with app_client(strict_settings, engine) as (_client, _engine, state):
        # Inicialmente online.
        first = await state.queue.check_engine_health()
        assert first.online is True
        assert first.busy is False

        # Duas falhas consecutivas não marcam offline (histerese de 3 falhas).
        engine.online = False
        fail1 = await state.queue.check_engine_health()
        assert fail1.online is True
        assert fail1.consecutive_failures == 1

        fail2 = await state.queue.check_engine_health()
        assert fail2.online is True
        assert fail2.consecutive_failures == 2

        # Terceira falha consecutiva marca offline.
        fail3 = await state.queue.check_engine_health()
        assert fail3.online is False
        assert fail3.consecutive_failures == 3

        # Ao voltar a responder, reseta contador e volta a ficar online.
        engine.online = True
        recovered = await state.queue.check_engine_health()
        assert recovered.online is True
        assert recovered.consecutive_failures == 0


async def test_health_check_busy_grace_suppresses_false_offline(settings: Settings) -> None:
    grace_settings = settings.model_copy(
        update={
            "engine_monitor_interval_seconds": 60.0,
            "engine_monitor_busy_interval_seconds": 60.0,
            "engine_offline_threshold": 2,
            "engine_busy_grace_seconds": 30.0,
        }
    )
    engine = FakeEngine(online=True)
    engine.gate = asyncio.Event()
    async with app_client(grace_settings, engine) as (client, _engine, state):
        created = (
            await client.post(
                "/api/generations",
                json={"prompt": "test busy", "width": 512, "height": 512, "steps": 4},
            )
        ).json()
        await asyncio.wait_for(engine.started_event.wait(), timeout=3)

        # Simula timeouts do ComfyUI durante geração ativa dentro do grace period.
        engine.online = False
        for _ in range(4):
            status = await state.queue.check_engine_health()
            assert status.online is True
            assert status.busy is True

        engine.online = True
        engine.gate.set()
        done = await wait_for_generation(client, created["id"])
        assert done["status"] == "completed"


def test_staged_progress_never_reaches_100_before_save(settings: Settings) -> None:
    engine = FakeEngine()
    app = create_app(settings, engine=engine)
    with TestClient(app) as client, client.websocket_connect("/ws") as websocket:
        assert websocket.receive_json()["type"] == "hello"

        response = client.post(
            "/api/generations",
            json={
                "prompt": "staged progress test",
                "width": 512,
                "height": 512,
                "steps": 4,
                "seed": 11,
            },
        )
        assert response.status_code == 202
        gen_id = response.json()["id"]

        progress_events: list[dict[str, Any]] = []
        stage_events: list[dict[str, Any]] = []
        completed: dict[str, Any] | None = None
        for _ in range(150):
            event = websocket.receive_json()
            if event["type"] == "generation.progress":
                progress_events.append(event["data"])
            elif event["type"] == "generation.stage":
                stage_events.append(event["data"])
            elif (
                event["type"] == "generation.updated"
                and event["data"]["generation"]["id"] == gen_id
                and event["data"]["generation"]["status"] == "completed"
            ):
                completed = event["data"]["generation"]
                break

        assert completed is not None
        assert completed["progress"] == 100.0
        assert completed["stage"] == GenerationStage.COMPLETED.value
        assert len(completed["images"]) == 1
        assert completed["metrics"]["total_duration_s"] >= 0
        # Nenhum evento de progresso durante running pode anunciar 100%.
        assert progress_events
        assert all(item["progress"] <= 99.0 for item in progress_events)
        stages_seen = [item["stage"] for item in stage_events]
        assert "base" in stages_seen
        assert "vae" in stages_seen
        assert "saving" in stages_seen


async def test_cancelled_job_never_shows_100_percent(settings: Settings) -> None:
    engine = FakeEngine()
    engine.gate = asyncio.Event()
    async with app_client(settings, engine) as (client, _engine, _state):
        created = (
            await client.post(
                "/api/generations",
                json={"prompt": "cancel check", "width": 512, "height": 512, "steps": 6},
            )
        ).json()
        await asyncio.wait_for(engine.started_event.wait(), timeout=3)
        await client.post(f"/api/generations/{created['id']}/cancel")
        cancelled = await wait_for_generation(client, created["id"])
        assert cancelled["status"] == "cancelled"
        assert cancelled["stage"] == GenerationStage.CANCELLED.value
        assert cancelled["progress"] == 0.0


async def test_startup_recovery_clears_100_percent_orphan(settings: Settings) -> None:
    state = AppState(settings, engine=FakeEngine())
    await state.db.init()
    async with state.db.session() as session:
        orphan = Generation(
            status=GenerationStatus.RUNNING,
            mode="txt2img",
            prompt="preso em 100 por cento",
            negative_prompt="",
            model="v1-5-pruned-emaonly.safetensors",
            width=512,
            height=512,
            count=1,
            seed=1,
            steps=20,
            cfg=7.0,
            sampler="dpmpp_2m",
            scheduler="karras",
            progress=100.0,
            current_step=20,
            total_steps=20,
        )
        session.add(orphan)
        await session.commit()
        orphan_id = orphan.id
    await state.db.dispose()

    app = create_app(settings, engine=FakeEngine())
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            recovered = (await client.get(f"/api/generations/{orphan_id}")).json()
            assert recovered["status"] == "failed"
            assert recovered["progress"] == 0.0
            assert recovered["stage"] == GenerationStage.FAILED.value


async def test_comfy_engine_stall_watchdog_interrupts(tmp_path: Path) -> None:
    settings = Settings(
        _env_file=None,
        data_dir=tmp_path / "data",
        comfyui_url="http://comfy.test:8188",
        comfyui_dir=tmp_path / "comfy",
        engine_poll_interval_seconds=0.01,
        generation_timeout_seconds=5.0,
        generation_stall_timeout_seconds=0.06,
        static_dir=tmp_path / "dist",
    )
    interrupted = False

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal interrupted
        if request.url.path == "/api/prompt":
            return httpx.Response(200, json={"prompt_id": "p-stall"})
        if request.url.path == "/api/history/p-stall":
            return httpx.Response(200, json={})
        if request.url.path == "/api/interrupt":
            interrupted = True
            return httpx.Response(200, content=b"")
        return httpx.Response(404)

    client = ComfyClient(
        settings.comfyui_url, http_transport=httpx.MockTransport(handler)
    )
    engine = ComfyEngine(settings, client=client)
    await engine.start()
    try:
        with pytest.raises(EngineGenerationError) as exc_info:
            await engine.generate(_spec(steps=4))
    finally:
        await engine.close()
    assert interrupted is True
    assert "sem progresso" in str(exc_info.value).lower()


def test_humanize_ram_oom_error() -> None:
    assert "RAM insuficiente" in humanize_comfy_error("RuntimeError: std::bad_alloc")
    assert "VRAM insuficiente" in humanize_comfy_error("torch.OutOfMemoryError: CUDA out of memory")
