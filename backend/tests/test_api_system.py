from __future__ import annotations

from pathlib import Path

import pytest

from app.config import Settings
from tests.conftest import FakeEngine, app_client

VALID_PAYLOAD = {
    "prompt": "Um guerreiro medieval com armadura dourada",
    "width": 512,
    "height": 512,
    "count": 1,
    "seed": -1,
    "steps": 25,
    "cfg": 7.0,
}


async def test_health_reports_online_engine(settings: Settings) -> None:
    async with app_client(settings) as (client, engine, _state):
        response = await client.get("/api/health")
        assert response.status_code == 200
        body = response.json()
        assert body["status"] == "ok"
        assert body["name"] == "ShadowGenerator"
        assert body["engine"]["online"] is True
        assert body["engine"]["device_name"] == "Fake GPU 6GB"
        assert body["engine"]["vram_total_mb"] == 6144
        assert body["queue"] == {"queued": 0, "running": 0}
        assert engine.health_calls >= 1


async def test_models_lists_supported_and_default(settings: Settings) -> None:
    async with app_client(settings) as (client, _engine, _state):
        response = await client.get("/api/models")
        assert response.status_code == 200
        body = response.json()
        names = [model["name"] for model in body["models"]]
        assert "v1-5-pruned-emaonly.safetensors" in names
        assert "sdxl_model.safetensors" in names
        assert "flux1_dev.safetensors" in names
        assert body["default_model"] == "v1-5-pruned-emaonly.safetensors"
        assert body["supported_families"] == ["sd15", "sdxl"]
        by_name = {model["name"]: model for model in body["models"]}
        supported = by_name["v1-5-pruned-emaonly.safetensors"]
        assert supported["supported"] is True
        assert supported["is_default"] is True
        assert supported["family"] == "sd15"
        assert supported["display_name"] == "Stable Diffusion 1.5 (base)"
        assert supported["recommended"] is False
        assert supported["license"] == "CreativeML OpenRAIL-M"
        sdxl = by_name["sdxl_model.safetensors"]
        assert sdxl["supported"] is True
        assert sdxl["family"] == "sdxl"
        unsupported = by_name["flux1_dev.safetensors"]
        assert unsupported["supported"] is False
        assert unsupported["family"] == "flux"
        assert "FLUX" in unsupported["reason"]


async def test_offline_engine_blocks_generation(settings: Settings) -> None:
    async with app_client(settings, online=False) as (client, _engine, _state):
        health = (await client.get("/api/health")).json()
        assert health["engine"]["online"] is False
        assert "ComfyUI" in health["engine"]["error"]

        response = await client.post("/api/generations", json=VALID_PAYLOAD)
        assert response.status_code == 503
        assert "offline" in response.json()["detail"].lower()

        listing = (await client.get("/api/generations")).json()
        assert listing["total"] == 0


async def test_no_models_installed_returns_503(settings: Settings, models_dir: Path) -> None:
    for path in models_dir.iterdir():
        path.unlink()
    async with app_client(settings) as (client, _engine, _state):
        models = (await client.get("/api/models")).json()
        assert models["models"] == []
        assert models["default_model"] is None

        response = await client.post("/api/generations", json=VALID_PAYLOAD)
        assert response.status_code == 503
        assert "Nenhum modelo" in response.json()["detail"]


async def test_unknown_and_unsupported_models_are_rejected(settings: Settings) -> None:
    async with app_client(settings) as (client, _engine, _state):
        unknown = await client.post(
            "/api/generations", json={**VALID_PAYLOAD, "model": "nao-existe.safetensors"}
        )
        assert unknown.status_code == 422
        assert "não está disponível" in unknown.json()["detail"]

        unsupported = await client.post(
            "/api/generations", json={**VALID_PAYLOAD, "model": "flux1_dev.safetensors"}
        )
        assert unsupported.status_code == 422
        assert "FLUX" in unsupported.json()["detail"]


@pytest.mark.parametrize(
    ("overrides", "expected_fragment"),
    [
        ({"prompt": ""}, "prompt não pode estar vazio"),
        ({"prompt": "   "}, "prompt não pode estar vazio"),
        ({"prompt": "x" * 2001}, "no máximo 2000"),
        ({"negative_prompt": "y" * 2001}, "no máximo 2000"),
        ({"width": 513}, "múltipla de 8"),
        ({"width": 128}, "entre 256 e 1536"),
        ({"height": 1600}, "entre 256 e 1536"),
        ({"width": 1536, "height": 1024}, "1.048.576 pixels"),
        ({"count": 0}, "entre 1 e 4"),
        ({"count": 5}, "entre 1 e 4"),
        ({"seed": -2}, "A seed deve ser"),
        ({"seed": 4294967296}, "A seed deve ser"),
        ({"steps": 0}, "steps devem estar"),
        ({"steps": 61}, "steps devem estar"),
        ({"cfg": 0.5}, "CFG deve estar"),
        ({"cfg": 25}, "CFG deve estar"),
        ({"mode": "inpaint"}, "Modo de geração"),
    ],
)
async def test_validation_errors(
    settings: Settings, overrides: dict, expected_fragment: str
) -> None:
    async with app_client(settings) as (client, _engine, _state):
        response = await client.post("/api/generations", json={**VALID_PAYLOAD, **overrides})
        assert response.status_code == 422
        detail = response.json()["detail"]
        assert isinstance(detail, str)
        assert expected_fragment.lower() in detail.lower()


async def test_extra_fields_are_rejected(settings: Settings) -> None:
    async with app_client(settings) as (client, _engine, _state):
        response = await client.post(
            "/api/generations", json={**VALID_PAYLOAD, "campo_desconhecido": 1}
        )
        assert response.status_code == 422


async def test_boundary_dimensions_are_accepted(settings: Settings) -> None:
    engine = FakeEngine()
    async with app_client(settings, engine) as (client, _engine, _state):
        response = await client.post(
            "/api/generations",
            json={**VALID_PAYLOAD, "width": 1536, "height": 512, "steps": 3, "count": 1},
        )
        assert response.status_code == 202
        generation = response.json()
        assert generation["status"] == "queued"
        assert generation["queue_position"] == 1
