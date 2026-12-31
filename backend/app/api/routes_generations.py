"""Rotas de gerações: criação, acompanhamento, cancelamento e exclusão."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import get_session, get_state
from app.db_models import Generation
from app.exceptions import EngineUnavailableError, InvalidParameterError, NotFoundError
from app.quality import validate_profile_constraints
from app.schemas import GenerationListOut, GenerationOut, GenerationRequest
from app.state import AppState

router = APIRouter(prefix="/api/generations", tags=["gerações"])


@router.post("", response_model=GenerationOut, status_code=status.HTTP_202_ACCEPTED)
async def create_generation(
    payload: GenerationRequest, state: AppState = Depends(get_state)
) -> GenerationOut:
    engine_status = await state.queue.check_engine_health()
    if not engine_status.online:
        raise EngineUnavailableError(
            "O motor de geração (ComfyUI) está offline. "
            f"Inicie o ComfyUI em {state.settings.comfyui_url} e tente novamente."
        )
    model = state.catalog.resolve(payload.model)
    limits = state.queue.active_limits()
    profile_error = validate_profile_constraints(
        width=payload.width,
        height=payload.height,
        steps=payload.steps,
        cfg=payload.cfg,
        count=payload.count,
        hires_fix=payload.hires_fix,
        hires_scale=payload.hires_scale,
        hires_steps=payload.hires_steps,
        upscale_factor=payload.upscale_factor,
        limits=limits,
        model_family=model.family,
    )
    if profile_error is not None:
        raise InvalidParameterError(profile_error)
    return await state.queue.enqueue(payload, model)


@router.get("", response_model=GenerationListOut)
async def list_generations(
    limit: int = Query(default=20, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_session),
    state: AppState = Depends(get_state),
) -> GenerationListOut:
    total = (await session.execute(select(func.count()).select_from(Generation))).scalar_one()
    result = await session.execute(
        select(Generation)
        .options(selectinload(Generation.images))
        .order_by(Generation.created_at.desc(), Generation.id.desc())
        .limit(limit)
        .offset(offset)
    )
    items = [
        GenerationOut.from_db(generation, state.queue.position_of(generation.id))
        for generation in result.scalars().all()
    ]
    return GenerationListOut(items=items, total=total, limit=limit, offset=offset)


@router.get("/{generation_id}", response_model=GenerationOut)
async def get_generation(
    generation_id: str,
    session: AsyncSession = Depends(get_session),
    state: AppState = Depends(get_state),
) -> GenerationOut:
    generation = await session.get(
        Generation, generation_id, options=[selectinload(Generation.images)]
    )
    if generation is None:
        raise NotFoundError("Geração não encontrada.")
    return GenerationOut.from_db(generation, state.queue.position_of(generation.id))


@router.post("/{generation_id}/cancel", response_model=GenerationOut)
async def cancel_generation(
    generation_id: str, state: AppState = Depends(get_state)
) -> GenerationOut:
    return await state.queue.cancel(generation_id)


@router.delete("/{generation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_generation(generation_id: str, state: AppState = Depends(get_state)) -> Response:
    await state.queue.delete(generation_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
