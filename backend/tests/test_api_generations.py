from __future__ import annotations

import asyncio

from sqlalchemy import select

from app.config import Settings
from app.db_models import Generation
from app.domain import GenerationStatus
from app.main import create_app
from app.state import AppState
from tests.conftest import FakeEngine, app_client, wait_for_generation, wait_until

BASE_PAYLOAD = {
    "prompt": "Um guerreiro medieval com armadura dourada e espada flamejante",
    "negative_prompt": "borrado, baixa qualidade",
    "width": 512,
    "height": 512,
    "count": 1,
    "seed": 42,
    "steps": 4,
    "cfg": 7.5,
}


async def test_generation_flow_and_image_endpoints(settings: Settings) -> None:
    engine = FakeEngine()
    async with app_client(settings, engine) as (client, _engine, _state):
        response = await client.post("/api/generations", json=BASE_PAYLOAD)
        assert response.status_code == 202
        created = response.json()
        assert created["status"] == "queued"
        assert created["model"] == "v1-5-pruned-emaonly.safetensors"
        generation_id = created["id"]

        completed = await wait_for_generation(client, generation_id)
        assert completed["status"] == "completed"
        assert completed["progress"] == 100.0
        assert completed["current_step"] == completed["total_steps"] == 4
        assert completed["started_at"] and completed["completed_at"]
        assert len(completed["images"]) == 1

        assert len(engine.calls) == 1
        call = engine.calls[0]
        assert call.prompt == BASE_PAYLOAD["prompt"]
        assert call.negative_prompt == "borrado, baixa qualidade"
        assert call.seed == 42
        assert call.width == 512 and call.height == 512
        assert call.steps == 4 and call.cfg == 7.5
        assert call.model == "v1-5-pruned-emaonly.safetensors"
        assert call.model_family == "sd15"
        assert call.mode == "txt2img"
        assert call.sampler and call.scheduler

        image = completed["images"][0]
        assert image["seed"] == 42
        assert image["width"] == 512 and image["height"] == 512
        assert image["position"] == 0
        assert image["prompt"] == BASE_PAYLOAD["prompt"]
        assert image["model"] == "v1-5-pruned-emaonly.safetensors"
        assert image["url"] == f"/api/images/{image['id']}/file"
        assert image["thumbnail_url"] == f"/api/images/{image['id']}/thumbnail"
        assert image["download_url"] == f"/api/images/{image['id']}/download"

        file_response = await client.get(image["url"])
        assert file_response.status_code == 200
        assert file_response.headers["content-type"] == "image/png"
        assert file_response.content.startswith(b"\x89PNG\r\n\x1a\n")
        assert "immutable" in file_response.headers["cache-control"]

        thumbnail_response = await client.get(image["thumbnail_url"])
        assert thumbnail_response.status_code == 200
        assert thumbnail_response.headers["content-type"] == "image/webp"

        download_response = await client.get(image["download_url"])
        assert download_response.status_code == 200
        disposition = download_response.headers["content-disposition"]
        assert "attachment" in disposition
        assert f"seed-{image['seed']}.png" in disposition

        metadata = (await client.get(f"/api/images/{image['id']}")).json()
        assert metadata["id"] == image["id"]
        assert metadata["prompt"] == BASE_PAYLOAD["prompt"]

        images_list = (await client.get("/api/images")).json()
        assert images_list["total"] == 1
        assert images_list["items"][0]["id"] == image["id"]

        generations_list = (await client.get("/api/generations")).json()
        assert generations_list["total"] == 1
        assert generations_list["items"][0]["id"] == generation_id
        assert generations_list["items"][0]["images"][0]["id"] == image["id"]

        detail = (await client.get(f"/api/generations/{generation_id}")).json()
        assert detail["id"] == generation_id

        missing = await client.get("/api/images/nao-existe")
        assert missing.status_code == 404
        missing_download = await client.get("/api/images/nao-existe/download")
        assert missing_download.status_code == 404

        # Arquivos realmente persistidos em disco.
        image_files = list((settings.images_dir).glob("*.png"))
        thumbnail_files = list((settings.thumbnails_dir).glob("*.webp"))
        assert len(image_files) == 1
        assert len(thumbnail_files) == 1


async def test_count_and_fixed_seed_generate_consecutive_seeds(settings: Settings) -> None:
    engine = FakeEngine()
    async with app_client(settings, engine) as (client, _engine, _state):
        response = await client.post(
            "/api/generations", json={**BASE_PAYLOAD, "count": 3, "seed": 100}
        )
        generation = await wait_for_generation(client, response.json()["id"])
        assert generation["status"] == "completed"
        assert [image["seed"] for image in generation["images"]] == [100, 101, 102]
        assert [image["position"] for image in generation["images"]] == [0, 1, 2]
        assert len(engine.calls) == 3
        assert [call.seed for call in engine.calls] == [100, 101, 102]
        assert generation["progress"] == 100.0


async def test_random_seed_generates_consecutive_actual_seeds(settings: Settings) -> None:
    engine = FakeEngine()
    async with app_client(settings, engine) as (client, _engine, _state):
        response = await client.post(
            "/api/generations", json={**BASE_PAYLOAD, "count": 2, "seed": -1}
        )
        created = response.json()
        assert created["seed"] == -1
        generation = await wait_for_generation(client, created["id"])
        seeds = [image["seed"] for image in generation["images"]]
        assert len(seeds) == 2
        assert 0 <= seeds[0] <= 4294967295
        assert seeds[1] == (seeds[0] + 1) % 4294967296


async def test_engine_failure_marks_generation_failed(settings: Settings) -> None:
    engine = FakeEngine(fail_with="VRAM insuficiente na GPU.")
    async with app_client(settings, engine) as (client, _engine, _state):
        response = await client.post("/api/generations", json=BASE_PAYLOAD)
        generation = await wait_for_generation(client, response.json()["id"])
        assert generation["status"] == "failed"
        assert generation["error"] == "VRAM insuficiente na GPU."
        assert generation["images"] == []


async def test_queue_processes_sequentially_and_cancel_queued(settings: Settings) -> None:
    engine = FakeEngine()
    engine.gate = asyncio.Event()
    async with app_client(settings, engine) as (client, _engine, _state):
        first = (await client.post("/api/generations", json={**BASE_PAYLOAD, "seed": 1})).json()
        await asyncio.wait_for(engine.started_event.wait(), timeout=3)
        first_state = (await client.get(f"/api/generations/{first['id']}")).json()
        assert first_state["status"] == "running"

        second = (await client.post("/api/generations", json={**BASE_PAYLOAD, "seed": 2})).json()
        third = (await client.post("/api/generations", json={**BASE_PAYLOAD, "seed": 3})).json()
        assert second["queue_position"] == 1
        assert third["queue_position"] == 2

        listed = (await client.get("/api/health")).json()
        assert listed["queue"] == {"queued": 2, "running": 1}

        cancel_response = await client.post(f"/api/generations/{second['id']}/cancel")
        assert cancel_response.status_code == 200
        assert cancel_response.json()["status"] == "cancelled"

        third_state = (await client.get(f"/api/generations/{third['id']}")).json()
        assert third_state["queue_position"] == 1

        engine.gate.set()
        first_done = await wait_for_generation(client, first["id"])
        assert first_done["status"] == "completed"
        third_done = await wait_for_generation(client, third["id"])
        assert third_done["status"] == "completed"
        second_state = (await client.get(f"/api/generations/{second['id']}")).json()
        assert second_state["status"] == "cancelled"
        assert [call.seed for call in engine.calls] == [1, 3]

        again = await client.post(f"/api/generations/{second['id']}/cancel")
        assert again.status_code == 409


async def test_cancel_running_generation_interrupts_engine(settings: Settings) -> None:
    engine = FakeEngine()
    engine.gate = asyncio.Event()
    async with app_client(settings, engine) as (client, _engine, _state):
        created = (await client.post("/api/generations", json={**BASE_PAYLOAD, "steps": 10})).json()
        await asyncio.wait_for(engine.started_event.wait(), timeout=3)
        response = await client.post(f"/api/generations/{created['id']}/cancel")
        assert response.status_code == 200
        assert response.json()["status"] in {"running", "cancelled"}
        final = await wait_for_generation(client, created["id"])
        assert final["status"] == "cancelled"
        assert final["error"] is None
        assert engine.interrupt_calls >= 1
        assert final["images"] == []


async def test_cancel_unknown_generation_returns_404(settings: Settings) -> None:
    async with app_client(settings) as (client, _engine, _state):
        response = await client.post("/api/generations/nao-existe/cancel")
        assert response.status_code == 404


async def test_delete_generation_removes_files_and_record(settings: Settings) -> None:
    async with app_client(settings, FakeEngine()) as (client, _engine, _state):
        created = (await client.post("/api/generations", json={**BASE_PAYLOAD, "count": 2})).json()
        generation = await wait_for_generation(client, created["id"])
        assert len(generation["images"]) == 2

        response = await client.delete(f"/api/generations/{created['id']}")
        assert response.status_code == 204
        assert (await client.get(f"/api/generations/{created['id']}")).status_code == 404
        assert list(settings.images_dir.glob("*")) == []
        assert list(settings.thumbnails_dir.glob("*")) == []
        assert (await client.get("/api/images")).json()["total"] == 0
        assert (await client.delete(f"/api/generations/{created['id']}")).status_code == 404


async def test_delete_active_generation_returns_conflict(settings: Settings) -> None:
    engine = FakeEngine()
    engine.gate = asyncio.Event()
    async with app_client(settings, engine) as (client, _engine, _state):
        created = (await client.post("/api/generations", json=BASE_PAYLOAD)).json()
        await asyncio.wait_for(engine.started_event.wait(), timeout=3)
        response = await client.delete(f"/api/generations/{created['id']}")
        assert response.status_code == 409
        engine.gate.set()
        await wait_for_generation(client, created["id"])


async def test_delete_images_updates_and_removes_generation(settings: Settings) -> None:
    async with app_client(settings, FakeEngine()) as (client, _engine, _state):
        created = (await client.post("/api/generations", json={**BASE_PAYLOAD, "count": 2})).json()
        generation = await wait_for_generation(client, created["id"])
        first_image, second_image = generation["images"]

        assert (await client.delete(f"/api/images/{first_image['id']}")).status_code == 204
        assert (await client.get(first_image["url"])).status_code == 404
        remaining = (await client.get(f"/api/generations/{created['id']}")).json()
        assert len(remaining["images"]) == 1
        assert remaining["images"][0]["id"] == second_image["id"]
        images_list = (await client.get("/api/images")).json()
        assert images_list["total"] == 1
        assert len(list(settings.images_dir.glob("*"))) == 1

        assert (await client.delete(f"/api/images/{second_image['id']}")).status_code == 204
        assert (await client.get(f"/api/generations/{created['id']}")).status_code == 404
        assert (await client.get("/api/images")).json()["total"] == 0
        assert list(settings.images_dir.glob("*")) == []
        assert (await client.delete(f"/api/images/{first_image['id']}")).status_code == 404


async def test_pagination_for_images_and_generations(settings: Settings) -> None:
    async with app_client(settings, FakeEngine()) as (client, _engine, _state):
        for index in range(3):
            created = (
                await client.post(
                    "/api/generations", json={**BASE_PAYLOAD, "seed": index, "steps": 2}
                )
            ).json()
            await wait_for_generation(client, created["id"])

        page1 = (await client.get("/api/images?limit=2&offset=0")).json()
        page2 = (await client.get("/api/images?limit=2&offset=2")).json()
        assert page1["total"] == page2["total"] == 3
        assert len(page1["items"]) == 2
        assert len(page2["items"]) == 1
        assert {item["id"] for item in page1["items"]}.isdisjoint(
            {item["id"] for item in page2["items"]}
        )

        generations = (await client.get("/api/generations?limit=2&offset=0")).json()
        assert generations["total"] == 3
        assert len(generations["items"]) == 2

        invalid = await client.get("/api/images?limit=0")
        assert invalid.status_code == 422


async def test_startup_recovers_queued_and_marks_running_jobs(settings: Settings) -> None:
    # Prepara o banco como se o processo anterior tivesse sido encerrado abruptamente.
    state = AppState(settings, engine=FakeEngine())
    await state.db.init()
    async with state.db.session() as session:
        running = Generation(
            status=GenerationStatus.RUNNING,
            mode="txt2img",
            prompt="em execução antes do reinício",
            negative_prompt="",
            model="v1-5-pruned-emaonly.safetensors",
            width=512,
            height=512,
            count=1,
            seed=1,
            steps=2,
            cfg=7.0,
            sampler="dpmpp_2m",
            scheduler="karras",
            total_steps=2,
        )
        queued = Generation(
            status=GenerationStatus.QUEUED,
            mode="txt2img",
            prompt="na fila antes do reinício",
            negative_prompt="",
            model="v1-5-pruned-emaonly.safetensors",
            width=512,
            height=512,
            count=1,
            seed=2,
            steps=2,
            cfg=7.0,
            sampler="dpmpp_2m",
            scheduler="karras",
            total_steps=2,
        )
        session.add_all([running, queued])
        await session.commit()
        running_id, queued_id = running.id, queued.id
    await state.db.dispose()

    engine = FakeEngine()
    app = create_app(settings, engine=engine)
    async with app.router.lifespan_context(app):
        import httpx

        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            failed = await wait_for_generation(client, running_id)
            assert failed["status"] == "failed"
            assert "reiniciado" in failed["error"]
            completed = await wait_for_generation(client, queued_id)
            assert completed["status"] == "completed"
            assert len(engine.calls) == 1
            assert engine.calls[0].seed == 2
            async with app.state.container.db.session() as session:
                rows = (await session.execute(select(Generation))).scalars().all()
                assert {row.status for row in rows} == {
                    GenerationStatus.FAILED,
                    GenerationStatus.COMPLETED,
                }


async def test_shutdown_marks_running_generation_failed(settings: Settings) -> None:
    engine = FakeEngine()
    engine.gate = asyncio.Event()
    app = create_app(settings, engine=engine)
    async with app.router.lifespan_context(app):
        import httpx

        transport = httpx.ASGITransport(app=app)
        async with httpx.AsyncClient(transport=transport, base_url="http://testserver") as client:
            created = (await client.post("/api/generations", json=BASE_PAYLOAD)).json()
            await asyncio.wait_for(engine.started_event.wait(), timeout=3)
            await wait_until(lambda: app.state.container.queue.queue_stats().running == 1)
    # Após desligar, o job em execução não pode ficar preso em "running".
    state = AppState(settings, engine=FakeEngine())
    await state.db.init()
    async with state.db.session() as session:
        generation = await session.get(Generation, created["id"])
        assert generation is not None
        assert generation.status == GenerationStatus.FAILED
    await state.db.dispose()
