from __future__ import annotations

import asyncio
import json
from typing import Any

import httpx
import pytest

from app.config import Settings
from app.engine.base import GenerationSpec
from app.engine.comfy_client import ComfyClient
from app.engine.comfy_engine import ComfyEngine
from app.exceptions import (
    EngineError,
    EngineGenerationError,
    EngineUnavailableError,
    GenerationCancelledError,
    UnsupportedModelError,
)
from tests.conftest import make_png_bytes


def make_spec(**overrides: Any) -> GenerationSpec:
    defaults = {
        "generation_id": "abcdef12-0000-0000-0000-000000000000",
        "image_index": 0,
        "mode": "txt2img",
        "prompt": "um castelo flutuante ao pôr do sol",
        "negative_prompt": "",
        "model": "v1-5-pruned-emaonly.safetensors",
        "model_family": "sd15",
        "width": 512,
        "height": 512,
        "steps": 3,
        "cfg": 7.0,
        "seed": 7,
        "sampler": "dpmpp_2m",
        "scheduler": "karras",
    }
    defaults.update(overrides)
    return GenerationSpec(**defaults)


def make_settings(tmp_path, **overrides) -> Settings:
    defaults = {
        "data_dir": tmp_path / "data",
        "comfyui_url": "http://comfy.test:8188",
        "comfyui_dir": tmp_path / "comfy",
        "engine_poll_interval_seconds": 0.01,
        "generation_timeout_seconds": 2.0,
        "static_dir": tmp_path / "dist",
    }
    defaults.update(overrides)
    return Settings(_env_file=None, **defaults)


def test_client_health_parses_system_stats() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/api/system_stats"
        return httpx.Response(
            200,
            json={
                "system": {"comfyui_version": "0.50.0"},
                "devices": [
                    {
                        "name": "cuda:0 NVIDIA GeForce GTX 1660 SUPER",
                        "vram_total": 6 * 1024**3,
                        "vram_free": 5 * 1024**3,
                    }
                ],
            },
        )

    client = ComfyClient("http://comfy.test:8188", http_transport=httpx.MockTransport(handler))
    health = asyncio.run(client.health())
    assert health.version == "0.50.0"
    assert health.device_name == "cuda:0 NVIDIA GeForce GTX 1660 SUPER"
    assert health.vram_total_mb == 6144
    assert health.vram_free_mb == 5120


def test_client_health_offline_raises_unavailable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("connection refused", request=request)

    client = ComfyClient("http://comfy.test:8188", http_transport=httpx.MockTransport(handler))
    with pytest.raises(EngineUnavailableError) as exc_info:
        asyncio.run(client.health())
    assert "comfy.test:8188" in str(exc_info.value)


def test_client_submit_and_error_formatting() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/prompt":
            payload = json.loads(request.content)
            assert payload["client_id"]
            assert payload["prompt"]["1"]["class_type"] == "CheckpointLoaderSimple"
            return httpx.Response(200, json={"prompt_id": "p-123", "number": 1})
        return httpx.Response(404)

    client = ComfyClient("http://comfy.test:8188", http_transport=httpx.MockTransport(handler))
    prompt_id = asyncio.run(client.submit({"1": {"class_type": "CheckpointLoaderSimple"}}))
    assert prompt_id == "p-123"

    def error_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            400,
            json={
                "error": {
                    "type": "prompt_outputs_failed_validation",
                    "message": "Prompt outputs failed validation",
                },
                "node_errors": {
                    "1": {
                        "errors": [
                            {
                                "message": "Value not in list",
                                "details": "ckpt_name: 'missing.safetensors' not in []",
                            }
                        ]
                    }
                },
            },
        )

    error_client = ComfyClient(
        "http://comfy.test:8188", http_transport=httpx.MockTransport(error_handler)
    )
    with pytest.raises(EngineError) as exc_info:
        asyncio.run(error_client.submit({}))
    message = str(exc_info.value)
    assert "rejeitou o workflow" in message
    assert "nó 1" in message
    assert "não foi encontrado" in message


def test_client_history_image_and_interrupt() -> None:
    png = make_png_bytes(8, 8)
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path)
        if request.url.path == "/api/history/p-1":
            return httpx.Response(200, json={"p-1": {"outputs": {}, "status": {"completed": True}}})
        if request.url.path == "/api/view":
            assert request.url.params["filename"] == "img.png"
            assert request.url.params["subfolder"] == "sub"
            assert request.url.params["type"] == "output"
            return httpx.Response(200, content=png)
        if request.url.path == "/api/interrupt":
            return httpx.Response(200, content=b"")
        return httpx.Response(404)

    client = ComfyClient("http://comfy.test:8188", http_transport=httpx.MockTransport(handler))
    history = asyncio.run(client.get_history("p-1"))
    assert "p-1" in history
    data = asyncio.run(client.get_image("img.png", "sub", "output"))
    assert data == png
    asyncio.run(client.interrupt())
    assert seen == ["/api/history/p-1", "/api/view", "/api/interrupt"]


def _build_engine(settings: Settings, handler) -> ComfyEngine:
    client = ComfyClient(
        settings.comfyui_url,
        health_timeout=0.5,
        http_transport=httpx.MockTransport(handler),
    )
    return ComfyEngine(settings, client=client)


async def test_engine_generate_success_with_progress_and_history(tmp_path) -> None:
    settings = make_settings(tmp_path)
    png = make_png_bytes(16, 16)
    history_calls = 0
    progress_sent = False
    engine_holder: dict[str, ComfyEngine] = {}

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal history_calls, progress_sent
        if request.url.path == "/api/prompt":
            payload = json.loads(request.content)
            graph = payload["prompt"]
            assert graph["5"]["inputs"]["seed"] == 7
            assert graph["5"]["inputs"]["steps"] == 3
            assert graph["1"]["inputs"]["ckpt_name"] == "v1-5-pruned-emaonly.safetensors"
            return httpx.Response(200, json={"prompt_id": "p-1"})
        if request.url.path == "/api/history/p-1":
            history_calls += 1
            if history_calls == 1:
                return httpx.Response(200, json={})
            return httpx.Response(
                200,
                json={
                    "p-1": {
                        "outputs": {
                            "7": {
                                "images": [
                                    {
                                        "filename": "shadow_abcdef12_00_00001_.png",
                                        "subfolder": "",
                                        "type": "output",
                                    }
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

    engine = _build_engine(settings, handler)
    engine_holder["engine"] = engine
    client = engine.client
    # Sem servidor WS real: injeta mensagem como se tivesse chegado pelo WebSocket.
    original_submit = client.submit

    async def submit_with_progress(workflow):
        prompt_id = await original_submit(workflow)
        client._handle_ws_message(
            json.dumps({"type": "progress", "data": {"value": 2, "max": 3, "prompt_id": prompt_id}})
        )
        return prompt_id

    client.submit = submit_with_progress  # type: ignore[method-assign]
    await engine.start()

    progress: list[tuple[int, int]] = []

    async def on_progress(value: int, maximum: int) -> None:
        progress.append((value, maximum))

    try:
        result = await engine.generate(make_spec(), on_progress=on_progress)
    finally:
        await engine.close()

    assert result.data == png
    assert result.seed == 7
    assert result.prompt_id == "p-1"
    assert (2, 3) in progress
    assert progress[-1] == (3, 3)
    assert history_calls >= 2


async def test_engine_generate_handles_execution_error_and_oom(tmp_path) -> None:
    settings = make_settings(tmp_path)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/prompt":
            return httpx.Response(200, json={"prompt_id": "p-err"})
        if request.url.path == "/api/history/p-err":
            return httpx.Response(
                200,
                json={
                    "p-err": {
                        "outputs": {},
                        "status": {
                            "status_str": "error",
                            "completed": False,
                            "messages": [
                                [
                                    "execution_error",
                                    {
                                        "exception_message": (
                                            "CUDA out of memory. Tried to allocate 2 GiB"
                                        ),
                                        "exception_type": "torch.OutOfMemoryError",
                                    },
                                ]
                            ],
                        },
                    }
                },
            )
        return httpx.Response(404)

    engine = _build_engine(settings, handler)
    await engine.start()
    try:
        with pytest.raises(EngineGenerationError) as exc_info:
            await engine.generate(make_spec())
    finally:
        await engine.close()
    assert "VRAM insuficiente" in str(exc_info.value)


async def test_engine_generate_rejects_unsupported_family(tmp_path) -> None:
    settings = make_settings(tmp_path)
    engine = _build_engine(settings, lambda request: httpx.Response(500))
    await engine.start()
    try:
        with pytest.raises(UnsupportedModelError):
            await engine.generate(make_spec(model_family="flux"))
    finally:
        await engine.close()


async def test_engine_generate_timeout(tmp_path) -> None:
    settings = make_settings(tmp_path, generation_timeout_seconds=0.05)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/prompt":
            return httpx.Response(200, json={"prompt_id": "p-slow"})
        if request.url.path == "/api/history/p-slow":
            return httpx.Response(200, json={})
        if request.url.path == "/api/interrupt":
            return httpx.Response(200, content=b"")
        return httpx.Response(404)

    engine = _build_engine(settings, handler)
    await engine.start()
    try:
        with pytest.raises(EngineGenerationError) as exc_info:
            await engine.generate(make_spec())
    finally:
        await engine.close()
    assert "tempo limite" in str(exc_info.value)


async def test_engine_generate_cancellation_interrupts(tmp_path) -> None:
    settings = make_settings(tmp_path)
    interrupted = False

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal interrupted
        if request.url.path == "/api/prompt":
            return httpx.Response(200, json={"prompt_id": "p-cancel"})
        if request.url.path == "/api/history/p-cancel":
            return httpx.Response(200, json={})
        if request.url.path == "/api/interrupt":
            interrupted = True
            return httpx.Response(200, content=b"")
        return httpx.Response(404)

    engine = _build_engine(settings, handler)
    await engine.start()
    cancel_event = asyncio.Event()
    cancel_event.set()
    try:
        with pytest.raises(GenerationCancelledError):
            await engine.generate(make_spec(), cancel_event=cancel_event)
    finally:
        await engine.close()
    # Cancelada antes do envio: nem chega a submeter ao ComfyUI.
    assert interrupted is False


async def test_engine_health_online_and_offline(tmp_path) -> None:
    settings = make_settings(tmp_path)

    def online_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "system": {"comfyui_version": "0.50.0"},
                "devices": [{"name": "GTX 1660 SUPER", "vram_total": 6144 * 1024**2}],
            },
        )

    online_engine = _build_engine(settings, online_handler)
    health = await online_engine.health()
    assert health.online is True
    assert health.device_name == "GTX 1660 SUPER"
    assert health.vram_total_mb == 6144

    def offline_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("refused", request=request)

    offline_engine = _build_engine(settings, offline_handler)
    offline = await offline_engine.health()
    assert offline.online is False
    assert offline.error and "ComfyUI" in offline.error


async def test_ws_listener_receives_realtime_progress() -> None:
    from websockets.asyncio.server import serve

    async def ws_handler(websocket) -> None:
        await websocket.send(
            json.dumps(
                {
                    "type": "progress",
                    "data": {"value": 3, "max": 20, "prompt_id": "p-ws"},
                }
            )
        )
        await asyncio.sleep(2)

    server = await serve(ws_handler, "127.0.0.1", 0)
    port = server.sockets[0].getsockname()[1]
    client = ComfyClient(f"http://127.0.0.1:{port}")
    await client.start()
    try:
        for _ in range(100):
            if client.latest_progress("p-ws") == (3, 20):
                break
            await asyncio.sleep(0.02)
        assert client.latest_progress("p-ws") == (3, 20)
        client.clear_prompt_state("p-ws")
        assert client.latest_progress("p-ws") is None
    finally:
        await client.close()
        server.close()
        await server.wait_closed()
