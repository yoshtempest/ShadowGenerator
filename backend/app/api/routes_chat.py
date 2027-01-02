"""Rotas do chat criativo: sessões persistentes, mensagens e contexto do bot local."""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, Query, Response, status
from pydantic import ValidationError
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import raiseload, selectinload

from app.api.deps import get_session, get_state
from app.constants import RANDOM_SEED
from app.db_models import ChatMessage, Conversation, Generation, utcnow
from app.exceptions import (
    EngineUnavailableError,
    InvalidParameterError,
    NotFoundError,
    ShadowError,
)
from app.quality import validate_profile_constraints
from app.schemas import (
    ChatConversationCreate,
    ChatConversationListOut,
    ChatConversationOut,
    ChatConversationSummaryOut,
    ChatMessageCreate,
    ChatTurnOut,
    GenerationRequest,
    ModelInfoOut,
)
from app.services.chat_bot import (
    DEFAULT_CONVERSATION_TITLE,
    BotReply,
    process_chat_message,
    sanitize_state,
    title_for_first_message,
)
from app.state import AppState

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/api/chat", tags=["chat"])


def _conversation_options():
    return [
        selectinload(Conversation.messages)
        .selectinload(ChatMessage.generation)
        .selectinload(Generation.images)
    ]


def _preview(text: str, limit: int = 220) -> str:
    cleaned = " ".join((text or "").split())
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: limit - 1].rstrip() + "…"


def _format_validation_error(exc: ValidationError) -> str:
    messages: list[str] = []
    for error in exc.errors():
        location = ".".join(
            str(part) for part in error.get("loc", ()) if part not in ("body", "query", "path")
        )
        message = str(error.get("msg", "Valor inválido."))
        if message.startswith("Value error, "):
            message = message[len("Value error, ") :]
        messages.append(f"{location}: {message}" if location else message)
    return "; ".join(messages) or "Parâmetros de geração inválidos."


async def _load_conversation(
    session: AsyncSession, conversation_id: str, *, populate_existing: bool = False
) -> Conversation:
    statement = (
        select(Conversation)
        .options(*_conversation_options())
        .where(Conversation.id == conversation_id)
    )
    if populate_existing:
        statement = statement.execution_options(populate_existing=True)
    conversation = (await session.execute(statement)).scalar_one_or_none()
    if conversation is None:
        raise NotFoundError("Conversa não encontrada.")
    return conversation


def _prepare_generation(
    reply: BotReply, payload: ChatMessageCreate, state: AppState
) -> tuple[GenerationRequest, ModelInfoOut]:
    options = payload.generation
    raw = options.model_dump() if options is not None else {}
    raw["prompt"] = reply.effective_prompt
    if reply.force_random_seed:
        raw["seed"] = RANDOM_SEED
    try:
        request = GenerationRequest(**raw)
    except ValidationError as exc:
        raise InvalidParameterError(_format_validation_error(exc)) from exc

    model = state.catalog.resolve(request.model)
    limits = state.queue.active_limits()
    profile_error = validate_profile_constraints(
        width=request.width,
        height=request.height,
        steps=request.steps,
        cfg=request.cfg,
        count=request.count,
        hires_fix=request.hires_fix,
        hires_scale=request.hires_scale,
        hires_steps=request.hires_steps,
        upscale_factor=request.upscale_factor,
        limits=limits,
        model_family=model.family,
    )
    if profile_error is not None:
        raise InvalidParameterError(profile_error)
    return request, model


@router.post(
    "/conversations",
    response_model=ChatConversationOut,
    status_code=status.HTTP_201_CREATED,
)
async def create_conversation(
    payload: ChatConversationCreate | None = None,
    session: AsyncSession = Depends(get_session),
) -> ChatConversationOut:
    title = (payload.title if payload is not None else None) or DEFAULT_CONVERSATION_TITLE
    conversation = Conversation(
        title=title,
        preview="",
        message_count=0,
        state=sanitize_state({}),
    )
    session.add(conversation)
    await session.commit()
    created = await _load_conversation(session, conversation.id)
    return ChatConversationOut.from_db(created)


@router.get("/conversations", response_model=ChatConversationListOut)
async def list_conversations(
    limit: int = Query(default=30, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_session),
) -> ChatConversationListOut:
    total = (
        await session.execute(select(func.count()).select_from(Conversation))
    ).scalar_one()
    result = await session.execute(
        select(Conversation)
        .options(raiseload(Conversation.messages))
        .order_by(Conversation.updated_at.desc(), Conversation.id.desc())
        .limit(limit)
        .offset(offset)
    )
    items = [
        ChatConversationSummaryOut.from_db(conversation)
        for conversation in result.scalars().all()
    ]
    return ChatConversationListOut(items=items, total=total, limit=limit, offset=offset)


@router.get("/conversations/{conversation_id}", response_model=ChatConversationOut)
async def get_conversation(
    conversation_id: str,
    session: AsyncSession = Depends(get_session),
    state: AppState = Depends(get_state),
) -> ChatConversationOut:
    conversation = await _load_conversation(session, conversation_id)
    return ChatConversationOut.from_db(
        conversation, position_of=state.queue.position_of
    )


@router.delete("/conversations/{conversation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_conversation(
    conversation_id: str,
    session: AsyncSession = Depends(get_session),
) -> Response:
    conversation = await _load_conversation(session, conversation_id)
    await session.delete(conversation)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post(
    "/conversations/{conversation_id}/messages",
    response_model=ChatTurnOut,
    status_code=status.HTTP_201_CREATED,
)
async def send_chat_message(
    conversation_id: str,
    payload: ChatMessageCreate,
    session: AsyncSession = Depends(get_session),
    state: AppState = Depends(get_state),
) -> ChatTurnOut:
    conversation = await _load_conversation(session, conversation_id)

    try:
        reply = process_chat_message(
            payload.message,
            conversation.state,
            has_generation=True,
        )
    except ValueError as exc:
        raise InvalidParameterError(str(exc)) from exc

    request: GenerationRequest | None = None
    model: ModelInfoOut | None = None
    if reply.should_generate:
        request, model = _prepare_generation(reply, payload, state)

    positions = [message.position for message in conversation.messages]
    next_position = (max(positions) + 1) if positions else 0
    now = utcnow()

    conversation.state = dict(reply.state)
    conversation.title = title_for_first_message(payload.message, conversation.title)
    conversation.message_count = max(0, int(conversation.message_count or 0)) + 2
    conversation.preview = _preview(reply.reply)
    conversation.updated_at = now

    user_message = ChatMessage(
        conversation_id=conversation.id,
        role="user",
        content=payload.message,
        position=next_position,
        meta={
            "intent": reply.intent,
            "effective_prompt": reply.effective_prompt,
        },
    )
    assistant_meta: dict[str, object] = {
        "intent": reply.intent,
        "effective_prompt": reply.effective_prompt,
        "context_used": reply.context_used,
        "prompt": reply.effective_prompt,
    }
    assistant_message = ChatMessage(
        conversation_id=conversation.id,
        role="assistant",
        content=reply.reply,
        position=next_position + 1,
        meta=assistant_meta,
    )
    session.add_all([user_message, assistant_message])
    await session.commit()

    generation_out = None
    if request is not None and model is not None:
        try:
            engine_status = await state.queue.check_engine_health()
            if not engine_status.online:
                raise EngineUnavailableError(
                    "O motor de geração (ComfyUI) está offline. "
                    f"Inicie o ComfyUI em {state.settings.comfyui_url} e tente novamente."
                )
            generation_out = await state.queue.enqueue(request, model)
            assistant_message.generation_id = generation_out.id
            assistant_message.meta = {
                **assistant_meta,
                "generation_id": generation_out.id,
            }
            conversation.updated_at = utcnow()
            await session.commit()
        except ShadowError as exc:
            logger.info("Chat não iniciou geração: %s", exc)
            note = f"Não consegui iniciar a geração agora: {exc}"
            assistant_message.content = f"{assistant_message.content}\n\n{note}"
            assistant_message.meta = {
                **assistant_meta,
                "generation_error": str(exc),
            }
            conversation.preview = _preview(assistant_message.content)
            conversation.updated_at = utcnow()
            await session.commit()

    fresh = await _load_conversation(session, conversation.id, populate_existing=True)
    conversation_out = ChatConversationOut.from_db(
        fresh, position_of=state.queue.position_of
    )
    messages_by_id = {message.id: message for message in conversation_out.messages}
    user_out = messages_by_id.get(user_message.id)
    assistant_out = messages_by_id.get(assistant_message.id)
    if user_out is None or assistant_out is None:  # pragma: no cover - salvaguarda
        raise NotFoundError("Mensagens recém-criadas não foram encontradas.")
    return ChatTurnOut(
        conversation=conversation_out,
        user_message=user_out,
        assistant_message=assistant_out,
        generation=generation_out,
    )
