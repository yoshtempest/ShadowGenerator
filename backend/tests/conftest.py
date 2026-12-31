from __future__ import annotations

import asyncio
import io
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import httpx
import pytest
from PIL import Image as PILImage

from app.config import Settings
from app.engine.base import Engine, EngineHealth, GenerationSpec, ImageResult
from app.exceptions import EngineGenerationError, GenerationCancelledError
from app.main import create_app


def make_png_bytes(
    width: int = 64, height: int = 64, color: tuple[int, int, int] = (245, 165, 36)
) -> bytes:
    buffer = io.BytesIO()
    image = PILImage.new("RGB", (width, height), color)
    image.save(buffer, format="PNG")
    return buffer.getvalue()


class FakeEngine(Engine):
    """Motor determinístico em memória para testes de API/fila."""

    def __init__(
        self,
        *,
        online: bool = True,
        delay: float = 0.0,
        fail_with: str | None = None,
        device_name: str = "Fake GPU 6GB",
        version: str = "0.0-test",
    ) -> None:
        self.online = online
        self.delay = delay
        self.fail_with = fail_with
        self.device_name = device_name
        self.version = version
        self.calls: list[GenerationSpec] = []
        self.health_calls = 0
        self.interrupt_calls = 0
        self.started = False
        self.closed = False
        self.gate: asyncio.Event | None = None
        self.started_event = asyncio.Event()
        self.interrupted_event = asyncio.Event()

    async def start(self) -> None:
        self.started = True

    async def close(self) -> None:
        self.closed = True

    async def health(self) -> EngineHealth:
        self.health_calls += 1
        if self.online:
            return EngineHealth(
                online=True,
                url="http://fake-comfy:8188",
                version=self.version,
                device_name=self.device_name,
                vram_total_mb=6144,
                vram_free_mb=5000,
            )
        return EngineHealth(
            online=False,
            url="http://fake-comfy:8188",
            error="Não foi possível conectar ao ComfyUI em http://fake-comfy:8188.",
        )

    async def interrupt(self) -> None:
        self.interrupt_calls += 1
        self.interrupted_event.set()

    async def generate(
        self,
        spec: GenerationSpec,
        *,
        on_progress: Any = None,
        on_stage: Any = None,
        cancel_event: asyncio.Event | None = None,
    ) -> ImageResult:
        self.calls.append(spec)
        self.started_event.set()
        if on_stage is not None:
            res = on_stage("base", None)
            if asyncio.iscoroutine(res):
                await res
        if on_progress is not None:
            result = on_progress(1, spec.steps)
            if asyncio.iscoroutine(result):
                await result
        if self.gate is not None:
            if cancel_event is not None:
                gate_task = asyncio.create_task(self.gate.wait())
                cancel_task = asyncio.create_task(cancel_event.wait())
                _done, pending = await asyncio.wait(
                    {gate_task, cancel_task}, return_when=asyncio.FIRST_COMPLETED
                )
                for task in pending:
                    task.cancel()
                await asyncio.gather(*pending, return_exceptions=True)
                if cancel_event.is_set():
                    raise GenerationCancelledError("Geração cancelada pelo usuário.")
            else:
                await self.gate.wait()
        for step in range(2, spec.steps + 1):
            if cancel_event is not None and cancel_event.is_set():
                raise GenerationCancelledError("Geração cancelada pelo usuário.")
            if on_progress is not None:
                result = on_progress(step, spec.steps)
                if asyncio.iscoroutine(result):
                    await result
            if self.delay:
                await asyncio.sleep(self.delay)
        if cancel_event is not None and cancel_event.is_set():
            raise GenerationCancelledError("Geração cancelada pelo usuário.")
        if on_stage is not None:
            res = on_stage("vae", None)
            if asyncio.iscoroutine(res):
                await res
        if self.fail_with:
            raise EngineGenerationError(self.fail_with)
        data = make_png_bytes(spec.width, spec.height, color=(spec.seed % 256, 90, 170))
        return ImageResult(
            data=data,
            seed=spec.seed,
            prompt_id=f"fake-{len(self.calls)}",
            meta={"engine": "fake"},
        )


@pytest.fixture
def models_dir(tmp_path: Path) -> Path:
    directory = tmp_path / "models"
    directory.mkdir()
    (directory / "v1-5-pruned-emaonly.safetensors").write_bytes(b"fake-sd15-weights")
    (directory / "sdxl_model.safetensors").write_bytes(b"fake-sdxl-weights")
    (directory / "flux1_dev.safetensors").write_bytes(b"fake-flux-weights")
    return directory


@pytest.fixture
def settings(tmp_path: Path, models_dir: Path) -> Settings:
    return Settings(
        _env_file=None,
        data_dir=tmp_path / "data",
        models_dir=models_dir,
        comfyui_url="http://127.0.0.1:65530",
        default_model=None,
        memory_profile="low",
        engine_monitor_interval_seconds=0.2,
        engine_monitor_busy_interval_seconds=0.2,
        engine_poll_interval_seconds=0.02,
        engine_offline_threshold=3,
        engine_busy_grace_seconds=0.5,
        generation_timeout_seconds=5.0,
        generation_stall_timeout_seconds=4.0,
        static_dir=tmp_path / "dist",
    )


@asynccontextmanager
async def app_client(
    settings: Settings,
    engine: FakeEngine | None = None,
    tempest: Any = None,
    **engine_kwargs: Any,
):
    fake_engine = engine or FakeEngine(**engine_kwargs)
    app = create_app(settings, engine=fake_engine, tempest=tempest)
    async with app.router.lifespan_context(app):
        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            yield client, fake_engine, app.state.container


async def wait_for_generation(
    client: httpx.AsyncClient,
    generation_id: str,
    statuses: set[str] | None = None,
    timeout: float = 8.0,
) -> dict[str, Any]:
    wanted = statuses or {"completed", "failed", "cancelled"}
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    last: dict[str, Any] = {}
    while loop.time() < deadline:
        response = await client.get(f"/api/generations/{generation_id}")
        assert response.status_code == 200, response.text
        last = response.json()
        if last["status"] in wanted:
            return last
        await asyncio.sleep(0.02)
    raise AssertionError(f"Geração não atingiu {wanted} em {timeout}s: {last}")


async def wait_until(predicate, timeout: float = 5.0) -> None:  # type: ignore[no-untyped-def]
    loop = asyncio.get_running_loop()
    deadline = loop.time() + timeout
    while loop.time() < deadline:
        if predicate():
            return
        await asyncio.sleep(0.01)
    raise AssertionError("Condição não satisfeita dentro do tempo limite.")
