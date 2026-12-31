from __future__ import annotations

import io
import json
from typing import Any

import httpx
import pytest
from PIL import Image as PILImage

from app.config import Settings
from app.services.tempest_search import (
    TempestNotConfiguredError,
    TempestSearchError,
    TempestSearchService,
    _parse_llm_json,
    build_visual_search_query,
)
from tests.conftest import app_client, wait_for_generation


def _settings_with_tempest(base: Settings, *, api_key: str | None = "tpk-secret-test") -> Settings:
    return base.model_copy(
        update={
            "tempest_url": "https://ai.buscar.app.br",
            "tempest_api_key": api_key,
            "tempest_use_llm": True,
            "tempest_use_extract": True,
        }
    )


def test_build_visual_search_query_adds_appearance_hint() -> None:
    assert (
        build_visual_search_query("Goku of Dragon Ball anime")
        == "Goku of Dragon Ball anime appearance visual design"
    )
    assert (
        build_visual_search_query("Goku character design anime")
        == "Goku character design anime"
    )
    assert build_visual_search_query("   ") == ""


def test_parse_llm_json_handles_fenced_and_plain_json() -> None:
    prompt, summary = _parse_llm_json(
        '```json\n{"prompt": "spiky black hair, orange gi", "summary": "Resumo"}\n```'
    )
    assert prompt == "spiky black hair, orange gi"
    assert summary == "Resumo"

    prompt2, summary2 = _parse_llm_json('Texto extra {"prompt": "blue armor", "summary": "Ok"} fim')
    assert prompt2 == "blue armor"
    assert summary2 == "Ok"
    assert _parse_llm_json("not json") == (None, None)


@pytest.mark.asyncio
async def test_tempest_research_uses_searxng_llm_and_cache(settings: Settings) -> None:
    requests_seen: list[tuple[str, str, str | None]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests_seen.append(
            (request.method, request.url.path, request.headers.get("authorization"))
        )
        if request.url.path == "/api/searxng/search":
            assert request.url.params["format"] == "json"
            assert "Goku" in request.url.params["q"]
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "title": "Son Goku - Dragon Ball Wiki",
                            "url": "https://dragonball.example/goku",
                            "content": (
                                "Son Goku is a Saiyan martial artist with iconic wild spiky "
                                "black hair, muscular build, orange martial arts gi with blue "
                                "undershirt, blue wristbands, blue belt sash, and blue boots "
                                "with red ties."
                            ),
                        },
                        {
                            "title": "Goku visual design",
                            "url": "https://anime.example/goku-design",
                            "content": (
                                "Created by Akira Toriyama, Goku wears the Turtle School "
                                "orange kimono gi with the Kame kanji emblem and dark eyes."
                            ),
                        },
                    ],
                    "infoboxes": [],
                },
            )
        if request.url.path == "/api/openai/v1/chat/completions":
            body = json.loads(request.content.decode("utf-8"))
            assert body["model"] == "default"
            assert body["response_format"] == {"type": "json_object"}
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "message": {
                                "content": json.dumps(
                                    {
                                        "prompt": (
                                            "Goku from Dragon Ball anime, spiky wild black hair, "
                                            "orange martial arts gi over navy blue undershirt, "
                                            "blue wristbands and sash, Kame kanji emblem, dynamic "
                                            "anime cel shading"
                                        ),
                                        "summary": (
                                            "Goku: cabelo preto espetado, quimono laranja com "
                                            "camiseta e faixas azuis no estilo anime Dragon Ball."
                                        ),
                                    }
                                )
                            }
                        }
                    ]
                },
            )
        raise AssertionError(f"Rota inesperada: {request.url}")

    cfg = _settings_with_tempest(settings)
    service = TempestSearchService(cfg, http_transport=httpx.MockTransport(handler))
    try:
        result = await service.research_prompt("Goku of Dragon Ball anime", style="anime")
        assert result.used_llm is True
        assert result.used_extract is False
        assert result.cached is False
        assert "spiky wild black hair" in result.enriched_prompt
        assert "quimono laranja" in result.summary
        assert len(result.sources) == 2
        assert requests_seen[0] == ("GET", "/api/searxng/search", "Bearer tpk-secret-test")
        assert requests_seen[1] == (
            "POST",
            "/api/openai/v1/chat/completions",
            "Bearer tpk-secret-test",
        )

        # Segunda chamada com mesmo prompt e estilo deve usar cache em memoria.
        cached = await service.research_prompt("Goku of Dragon Ball anime", style="anime")
        assert cached.cached is True
        assert cached.enriched_prompt == result.enriched_prompt
        assert len(requests_seen) == 2
    finally:
        await service.close()


@pytest.mark.asyncio
async def test_tempest_extract_and_fallback_when_llm_unavailable(settings: Settings) -> None:
    paths: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        paths.append(request.url.path)
        if request.url.path == "/api/searxng/search":
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "title": "Goku",
                            "url": "https://example.org/goku",
                            "content": "Dragon Ball protagonist.",
                        }
                    ]
                },
            )
        if request.url.path == "/api/extract":
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "url": "https://example.org/goku",
                            "ok": True,
                            "text": (
                                "Goku has spiky black hair and wears an orange martial arts gi "
                                "with a blue undershirt and wristbands."
                            ),
                        }
                    ]
                },
            )
        if request.url.path == "/api/openai/v1/chat/completions":
            return httpx.Response(503, json={"detail": "LLM offline"})
        raise AssertionError(f"Rota inesperada: {request.url}")

    cfg = _settings_with_tempest(settings)
    service = TempestSearchService(cfg, http_transport=httpx.MockTransport(handler))
    try:
        result = await service.research_prompt("Goku of Dragon Ball anime")
        assert paths == [
            "/api/searxng/search",
            "/api/extract",
            "/api/openai/v1/chat/completions",
        ]
        assert result.used_extract is True
        assert result.used_llm is False
        assert "spiky black hair" in result.enriched_prompt
        assert "Tempest-AI" in result.summary
    finally:
        await service.close()


@pytest.mark.asyncio
async def test_tempest_errors_missing_key_and_unauthorized(settings: Settings) -> None:
    unconfigured = TempestSearchService(_settings_with_tempest(settings, api_key=None))
    assert unconfigured.configured is False
    with pytest.raises(TempestNotConfiguredError):
        await unconfigured.research_prompt("Goku")

    def unauthorized_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"detail": "INVALID_API_KEY"})

    bad_key_service = TempestSearchService(
        _settings_with_tempest(settings, api_key="wrong"),
        http_transport=httpx.MockTransport(unauthorized_handler),
    )
    try:
        with pytest.raises(TempestSearchError, match="401"):
            await bad_key_service.research_prompt("Goku")
    finally:
        await bad_key_service.close()


@pytest.mark.asyncio
async def test_api_health_and_research_endpoint(settings: Settings) -> None:
    # 1. Sem chave configurada: /api/health mostra configured=False e /api/prompts/research -> 503.
    async with app_client(_settings_with_tempest(settings, api_key=None)) as (client, _, _):
        health = await client.get("/api/health")
        assert health.status_code == 200
        health_data = health.json()
        assert health_data["tempest"] == {
            "configured": False,
            "url": "https://ai.buscar.app.br",
        }
        research_resp = await client.post(
            "/api/prompts/research", json={"prompt": "Goku of Dragon Ball anime", "style": "anime"}
        )
        assert research_resp.status_code == 503
        assert "SHADOW_TEMPEST_API_KEY" in research_resp.json()["detail"]

    # 2. Com Tempest-AI mockado: /api/health nunca vaza a chave e /api/prompts/research -> 200.
    def mock_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/searxng/search":
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "title": "Goku Wiki",
                            "url": "https://wiki.example/goku",
                            "content": (
                                "Son Goku has spiky black hair, wears an orange martial arts gi "
                                "with blue belt, blue wristbands, and martial arts boots."
                            ),
                        }
                    ]
                },
            )
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "prompt": "Goku from Dragon Ball, spiky black hair, orange gi",
                                    "summary": "Goku com cabelo espetado preto e quimono laranja.",
                                }
                            )
                        }
                    }
                ]
            },
        )

    cfg = _settings_with_tempest(settings, api_key="tpk-super-secret-value")
    tempest = TempestSearchService(cfg, http_transport=httpx.MockTransport(mock_handler))
    async with app_client(cfg, tempest=tempest) as (client, _, _):
        health = await client.get("/api/health")
        assert health.status_code == 200
        assert "tpk-super-secret-value" not in health.text
        assert health.json()["tempest"]["configured"] is True

        resp = await client.post(
            "/api/prompts/research",
            json={"prompt": "Goku of Dragon Ball anime", "style": "anime"},
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["original_prompt"] == "Goku of Dragon Ball anime"
        assert "spiky black hair" in data["enriched_prompt"]
        assert data["used_llm"] is True
        assert data["sources"][0]["url"] == "https://wiki.example/goku"


@pytest.mark.asyncio
async def test_generation_with_web_search_enriches_prompt_and_metadata(settings: Settings) -> None:
    def mock_handler(request: httpx.Request) -> httpx.Response:
        if request.url.path == "/api/searxng/search":
            return httpx.Response(
                200,
                json={
                    "results": [
                        {
                            "title": "Goku Wiki",
                            "url": "https://wiki.example/goku",
                            "content": (
                                "Son Goku wears an orange martial arts gi with blue undershirt, "
                                "blue belt and wristbands, and has wild spiky black hair."
                            ),
                        }
                    ]
                },
            )
        return httpx.Response(
            200,
            json={
                "choices": [
                    {
                        "message": {
                            "content": json.dumps(
                                {
                                    "prompt": (
                                        "Goku from Dragon Ball, spiky black hair, orange martial "
                                        "arts gi with blue undershirt and wristbands"
                                    ),
                                    "summary": "Goku: cabelo preto espetado e quimono laranja.",
                                }
                            )
                        }
                    }
                ]
            },
        )

    cfg = _settings_with_tempest(settings)
    tempest = TempestSearchService(cfg, http_transport=httpx.MockTransport(mock_handler))
    async with app_client(cfg, tempest=tempest) as (client, engine, _):
        created = await client.post(
            "/api/generations",
            json={
                "prompt": "Goku of Dragon Ball anime",
                "style": "anime",
                "width": 512,
                "height": 512,
                "steps": 4,
                "web_search": True,
            },
        )
        assert created.status_code == 202, created.text
        gen_id = created.json()["id"]
        assert created.json()["web_search"] is True

        final = await wait_for_generation(client, gen_id)
        assert final["status"] == "completed"
        assert final["original_prompt"] == "Goku of Dragon Ball anime"
        assert "spiky black hair" in final["prompt"]
        assert final["web_research"]["used_llm"] is True
        assert final["web_research"]["summary"].startswith("Goku:")

        # Motor recebeu o prompt enriquecido + estilo anime.
        assert len(engine.calls) == 1
        assert "spiky black hair" in engine.calls[0].prompt
        assert "anime" in engine.calls[0].prompt.lower()

        # Imagem e PNG carregam os metadados da pesquisa.
        image = final["images"][0]
        assert image["web_research"]["summary"].startswith("Goku:")
        file_resp = await client.get(image["url"])
        assert file_resp.status_code == 200
        with PILImage.open(io.BytesIO(file_resp.content)) as pil_img:
            meta: dict[str, Any] = json.loads(pil_img.info["shadowgenerator"])
            assert meta["web_research"]["used_llm"] is True
            assert meta["original_prompt"] == "Goku of Dragon Ball anime"


@pytest.mark.asyncio
async def test_generation_with_web_search_falls_back_gracefully_on_error(
    settings: Settings,
) -> None:
    def failing_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(502, json={"detail": "SEARCH_UPSTREAM_ERROR"})

    cfg = _settings_with_tempest(settings)
    tempest = TempestSearchService(cfg, http_transport=httpx.MockTransport(failing_handler))
    async with app_client(cfg, tempest=tempest) as (client, engine, _):
        created = await client.post(
            "/api/generations",
            json={
                "prompt": "Goku of Dragon Ball anime",
                "width": 512,
                "height": 512,
                "steps": 4,
                "web_search": True,
            },
        )
        assert created.status_code == 202, created.text
        final = await wait_for_generation(client, created.json()["id"])
        assert final["status"] == "completed"
        assert engine.calls[0].prompt == "Goku of Dragon Ball anime"
        assert final["web_research"]["error"] is not None
