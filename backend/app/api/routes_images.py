"""Rotas de imagens: histórico paginado, arquivos, download e exclusão."""

from __future__ import annotations

from fastapi import APIRouter, Depends, Query, Response, status
from fastapi.responses import FileResponse
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.api.deps import get_session, get_state
from app.db_models import Image
from app.exceptions import NotFoundError
from app.schemas import ImageListOut, ImageOut
from app.state import AppState

router = APIRouter(prefix="/api/images", tags=["imagens"])

IMMUTABLE_CACHE = {"Cache-Control": "public, max-age=31536000, immutable"}


async def _get_image_or_404(session: AsyncSession, image_id: str) -> Image:
    image = await session.get(Image, image_id)
    if image is None:
        raise NotFoundError("Imagem não encontrada.")
    return image


@router.get("", response_model=ImageListOut)
async def list_images(
    limit: int = Query(default=30, ge=1, le=100),
    offset: int = Query(default=0, ge=0),
    session: AsyncSession = Depends(get_session),
) -> ImageListOut:
    total = (await session.execute(select(func.count()).select_from(Image))).scalar_one()
    result = await session.execute(
        select(Image)
        .options(selectinload(Image.generation))
        .order_by(Image.created_at.desc(), Image.id.desc())
        .limit(limit)
        .offset(offset)
    )
    items = [
        ImageOut.from_db(image) for image in result.scalars().all() if image.generation is not None
    ]
    return ImageListOut(items=items, total=total, limit=limit, offset=offset)


@router.get("/{image_id}", response_model=ImageOut)
async def get_image(image_id: str, session: AsyncSession = Depends(get_session)) -> ImageOut:
    image = await session.get(Image, image_id, options=[selectinload(Image.generation)])
    if image is None or image.generation is None:
        raise NotFoundError("Imagem não encontrada.")
    return ImageOut.from_db(image)


@router.get("/{image_id}/file")
async def get_image_file(
    image_id: str,
    session: AsyncSession = Depends(get_session),
    state: AppState = Depends(get_state),
) -> FileResponse:
    image = await _get_image_or_404(session, image_id)
    path = state.storage.image_path(image)
    if not path.is_file():
        raise NotFoundError("Arquivo da imagem não encontrado no disco.")
    return FileResponse(path, media_type=_media_type(path.suffix), headers=IMMUTABLE_CACHE)


@router.get("/{image_id}/thumbnail")
async def get_image_thumbnail(
    image_id: str,
    session: AsyncSession = Depends(get_session),
    state: AppState = Depends(get_state),
) -> FileResponse:
    image = await _get_image_or_404(session, image_id)
    thumbnail = state.storage.thumbnail_path(image)
    if thumbnail is not None and thumbnail.is_file():
        return FileResponse(thumbnail, media_type="image/webp", headers=IMMUTABLE_CACHE)
    original = state.storage.image_path(image)
    if not original.is_file():
        raise NotFoundError("Arquivo da imagem não encontrado no disco.")
    return FileResponse(original, media_type=_media_type(original.suffix), headers=IMMUTABLE_CACHE)


@router.get("/{image_id}/download")
async def download_image(
    image_id: str,
    session: AsyncSession = Depends(get_session),
    state: AppState = Depends(get_state),
) -> FileResponse:
    image = await _get_image_or_404(session, image_id)
    path = state.storage.image_path(image)
    if not path.is_file():
        raise NotFoundError("Arquivo da imagem não encontrado no disco.")
    download_name = f"shadow-{image.id[:8]}-seed-{image.seed}{path.suffix}"
    return FileResponse(
        path,
        media_type=_media_type(path.suffix),
        filename=download_name,
        headers={"Cache-Control": "no-store"},
    )


@router.delete("/{image_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_image(image_id: str, state: AppState = Depends(get_state)) -> Response:
    await state.queue.delete_image(image_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def _media_type(suffix: str) -> str:
    lowered = suffix.lower()
    if lowered in (".jpg", ".jpeg"):
        return "image/jpeg"
    if lowered == ".webp":
        return "image/webp"
    return "image/png"
