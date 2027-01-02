from __future__ import annotations

import pytest

from app.config import Settings
from app.services.chat_bot import process_chat_message, translate_pt_visual_fragment
from tests.conftest import FakeEngine, app_client, wait_for_generation

CHAT_GENERATION = {
    "width": 512,
    "height": 512,
    "steps": 4,
    "cfg": 7.5,
}


def test_translate_visual_fragment_keeps_unknown_words() -> None:
    translated = translate_pt_visual_fragment("Um guerreiro com chapéu vermelho")
    lowered = translated.lower()
    assert "warrior" in lowered
    assert "red hat" in lowered
    assert "xylophone" in translate_pt_visual_fragment("xylophone").lower()


def test_chat_bot_remembers_and_evolves_scene() -> None:
    first = process_chat_message("Um guerreiro medieval com armadura dourada", {})
    assert first.should_generate is True
    assert first.context_used is False
    lowered = first.effective_prompt.lower()
    assert "warrior" in lowered
    assert "armor" in lowered
    assert "golden" in lowered
    assert first.state["current_prompt"] == first.effective_prompt

    second = process_chat_message("adicione um chapéu vermelho", first.state)
    assert second.should_generate is True
    assert second.context_used is True
    assert second.effective_prompt.startswith(first.effective_prompt)
    assert "red hat" in second.effective_prompt.lower()
    assert len(second.state["previous_prompts"]) == 1

    removed = process_chat_message("remova o chapéu", second.state)
    assert removed.should_generate is True
    assert "hat" not in removed.effective_prompt.lower()
    assert "warrior" in removed.effective_prompt.lower()

    undone = process_chat_message("/desfazer", removed.state)
    assert undone.intent == "undo"
    assert undone.effective_prompt == second.effective_prompt

    variation = process_chat_message("outra versão", first.state)
    assert variation.should_generate is True
    assert variation.force_random_seed is True
    assert variation.effective_prompt == first.effective_prompt


def test_chat_bot_replace_remove_help_context_and_new_scene() -> None:
    state = {"current_prompt": "medieval knight in a castle, dark background"}
    replaced = process_chat_message("mude o fundo para uma floresta", state)
    assert replaced.intent == "replace"
    assert "forest" in replaced.effective_prompt.lower()
    assert "castle" in replaced.effective_prompt.lower()
    assert "dark background" not in replaced.effective_prompt.lower()

    help_reply = process_chat_message("/ajuda", replaced.state)
    assert help_reply.should_generate is False
    assert help_reply.intent == "help"
    assert "/contexto" in help_reply.reply

    context = process_chat_message("/contexto", replaced.state)
    assert context.should_generate is False
    assert replaced.effective_prompt in context.reply

    new_scene = process_chat_message("nova cena: um gato preto", replaced.state)
    assert new_scene.should_generate is True
    assert new_scene.context_used is False
    assert "cat" in new_scene.effective_prompt.lower()
    assert "knights" not in new_scene.effective_prompt.lower()

    pending = process_chat_message("nova cena", replaced.state)
    assert pending.should_generate is False
    assert pending.state["current_prompt"] == ""

    with pytest.raises(ValueError):
        process_chat_message("   ", state)
    with pytest.raises(ValueError):
        process_chat_message("x" * 2001, state)


async def test_chat_conversation_flow_and_context_memory(settings: Settings) -> None:
    engine = FakeEngine()
    async with app_client(settings, engine) as (client, _engine, state):
        created = await client.post("/api/chat/conversations", json={})
        assert created.status_code == 201
        conversation = created.json()
        conversation_id = conversation["id"]
        assert conversation["title"] == "Novo chat"
        assert conversation["message_count"] == 0
        assert conversation["messages"] == []

        first_response = await client.post(
            f"/api/chat/conversations/{conversation_id}/messages",
            json={
                "message": "Um guerreiro medieval com armadura dourada",
                "generation": CHAT_GENERATION,
            },
        )
        assert first_response.status_code == 201, first_response.text
        first_turn = first_response.json()
        assert len(first_turn["conversation"]["messages"]) == 2
        assert [m["role"] for m in first_turn["conversation"]["messages"]] == [
            "user",
            "assistant",
        ]
        assert first_turn["conversation"]["title"] == "Um guerreiro medieval com armadura dourada"
        assistant = first_turn["assistant_message"]
        first_prompt = assistant["meta"]["effective_prompt"]
        assert "warrior" in first_prompt.lower()
        assert "armor" in first_prompt.lower()
        generation = first_turn["generation"]
        assert generation is not None
        assert assistant["generation_id"] == generation["id"]
        assert generation["original_prompt"] == first_prompt
        assert generation["status"] in {"queued", "running", "completed"}
        assert assistant["generation"]["id"] == generation["id"]

        completed = await wait_for_generation(client, generation["id"])
        assert completed["status"] == "completed"
        assert len(completed["images"]) == 1

        second_response = await client.post(
            f"/api/chat/conversations/{conversation_id}/messages",
            json={
                "message": "adicione um chapéu vermelho",
                "generation": {**CHAT_GENERATION, "seed": -1},
            },
        )
        assert second_response.status_code == 201, second_response.text
        second_turn = second_response.json()
        second_assistant = second_turn["assistant_message"]
        second_prompt = second_assistant["meta"]["effective_prompt"]
        assert second_prompt.startswith(first_prompt)
        assert "red hat" in second_prompt.lower()
        assert second_assistant["meta"]["context_used"] is True
        assert len(second_turn["conversation"]["messages"]) == 4
        second_generation = second_turn["generation"]
        assert second_generation is not None
        assert second_generation["original_prompt"] == second_prompt

        completed_second = await wait_for_generation(client, second_generation["id"])
        assert completed_second["status"] == "completed"
        assert len(engine.calls) == 2
        assert engine.calls[1].prompt == second_prompt

        detail_response = await client.get(f"/api/chat/conversations/{conversation_id}")
        assert detail_response.status_code == 200
        detail = detail_response.json()
        assert detail["message_count"] == 4
        assert len(detail["messages"]) == 4
        bot_messages = [m for m in detail["messages"] if m["role"] == "assistant"]
        assert bot_messages[0]["generation"]["images"][0]["id"] == completed["images"][0]["id"]
        assert detail["state"]["current_prompt"] == second_prompt
        assert detail["current_prompt"] == second_prompt
        assert detail["preview"]

        listing = (await client.get("/api/chat/conversations")).json()
        assert listing["total"] == 1
        assert listing["items"][0]["id"] == conversation_id
        assert listing["items"][0]["message_count"] == 4
        assert listing["items"][0]["current_prompt"] == second_prompt
        assert state.queue.position_of(second_generation["id"]) is None


async def test_chat_new_conversation_is_isolated_and_deletable(settings: Settings) -> None:
    engine = FakeEngine()
    async with app_client(settings, engine) as (client, _engine, _state):
        first = (await client.post("/api/chat/conversations", json={})).json()
        first_turn = (
            await client.post(
                f"/api/chat/conversations/{first['id']}/messages",
                json={
                    "message": "Um guerreiro medieval com armadura dourada",
                    "generation": CHAT_GENERATION,
                },
            )
        ).json()
        first_generation_id = first_turn["generation"]["id"]
        await wait_for_generation(client, first_generation_id)

        second = await client.post(
            "/api/chat/conversations", json={"title": "Gatos e paisagens"}
        )
        assert second.status_code == 201
        second_conversation = second.json()
        assert second_conversation["title"] == "Gatos e paisagens"
        assert second_conversation["messages"] == []

        second_turn_response = await client.post(
            f"/api/chat/conversations/{second_conversation['id']}/messages",
            json={
                "message": "Um gato preto dormindo",
                "generation": CHAT_GENERATION,
            },
        )
        assert second_turn_response.status_code == 201
        second_turn = second_turn_response.json()
        assert second_turn["conversation"]["title"] == "Gatos e paisagens"
        second_prompt = second_turn["assistant_message"]["meta"]["effective_prompt"]
        assert "cat" in second_prompt.lower()
        assert "warrior" not in second_prompt.lower()
        assert second_turn["assistant_message"]["meta"]["context_used"] is False
        await wait_for_generation(client, second_turn["generation"]["id"])

        listing = (await client.get("/api/chat/conversations")).json()
        assert listing["total"] == 2
        assert listing["items"][0]["id"] == second_conversation["id"]

        deleted = await client.delete(f"/api/chat/conversations/{first['id']}")
        assert deleted.status_code == 204
        missing = await client.get(f"/api/chat/conversations/{first['id']}")
        assert missing.status_code == 404
        missing_send = await client.post(
            f"/api/chat/conversations/{first['id']}/messages",
            json={"message": "oi"},
        )
        assert missing_send.status_code == 404
        assert (await client.delete(f"/api/chat/conversations/{first['id']}")).status_code == 404

        # Excluir a conversa não apaga as imagens/gerações da galeria.
        generations = (await client.get("/api/generations")).json()
        assert generations["total"] == 2
        assert any(item["id"] == first_generation_id for item in generations["items"])


async def test_chat_validation_and_offline_engine(settings: Settings) -> None:
    engine = FakeEngine()
    async with app_client(settings, engine) as (client, _engine, _state):
        conversation = (await client.post("/api/chat/conversations", json={})).json()
        conversation_id = conversation["id"]

        empty = await client.post(
            f"/api/chat/conversations/{conversation_id}/messages",
            json={"message": "   "},
        )
        assert empty.status_code == 422

        too_long = await client.post(
            f"/api/chat/conversations/{conversation_id}/messages",
            json={"message": "x" * 2001},
        )
        assert too_long.status_code == 422

        bad_options = await client.post(
            f"/api/chat/conversations/{conversation_id}/messages",
            json={
                "message": "Um castelo",
                "generation": {**CHAT_GENERATION, "steps": 999},
            },
        )
        assert bad_options.status_code == 422

        after_errors = (await client.get(f"/api/chat/conversations/{conversation_id}")).json()
        assert after_errors["messages"] == []
        assert after_errors["message_count"] == 0

    offline_engine = FakeEngine(online=False)
    async with app_client(settings, offline_engine) as (client, _engine, _state):
        conversation = (await client.post("/api/chat/conversations", json={})).json()
        response = await client.post(
            f"/api/chat/conversations/{conversation['id']}/messages",
            json={"message": "Um castelo medieval", "generation": CHAT_GENERATION},
        )
        assert response.status_code == 201, response.text
        turn = response.json()
        assert turn["generation"] is None
        assistant = turn["assistant_message"]
        assert assistant["generation_id"] is None
        assert "Não consegui iniciar a geração" in assistant["content"]
        assert "generation_error" in assistant["meta"]
        assert len(turn["conversation"]["messages"]) == 2
        assert turn["conversation"]["message_count"] == 2
        assert turn["conversation"]["state"]["current_prompt"] == (
            assistant["meta"]["effective_prompt"]
        )


async def test_chat_sessions_persist_across_restart(settings: Settings) -> None:
    engine = FakeEngine()
    async with app_client(settings, engine) as (client, _engine, _state):
        conversation = (await client.post("/api/chat/conversations", json={})).json()
        conversation_id = conversation["id"]
        response = await client.post(
            f"/api/chat/conversations/{conversation_id}/messages",
            json={
                "message": "Um farol antigo em um penhasco",
                "generation": CHAT_GENERATION,
            },
        )
        turn = response.json()
        await wait_for_generation(client, turn["generation"]["id"])
        first_prompt = turn["assistant_message"]["meta"]["effective_prompt"]

    restarted_engine = FakeEngine()
    async with app_client(settings, restarted_engine) as (client, _engine, _state):
        listing = (await client.get("/api/chat/conversations")).json()
        assert listing["total"] == 1
        assert listing["items"][0]["id"] == conversation_id
        detail = (await client.get(f"/api/chat/conversations/{conversation_id}")).json()
        assert len(detail["messages"]) == 2
        assert detail["state"]["current_prompt"] == first_prompt

        follow_up = await client.post(
            f"/api/chat/conversations/{conversation_id}/messages",
            json={
                "message": "adicione uma tempestade",
                "generation": CHAT_GENERATION,
            },
        )
        assert follow_up.status_code == 201
        follow_turn = follow_up.json()
        follow_prompt = follow_turn["assistant_message"]["meta"]["effective_prompt"]
        assert follow_prompt.startswith(first_prompt)
        assert "storm" in follow_prompt.lower()
        await wait_for_generation(client, follow_turn["generation"]["id"])
