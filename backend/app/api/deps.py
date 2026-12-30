"""Dependências FastAPI compartilhadas pelas rotas."""

from __future__ import annotations

from collections.abc import AsyncIterator

from fastapi import Request
from sqlalchemy.ext.asyncio import AsyncSession

from app.state import AppState


def get_state(request: Request) -> AppState:
    return request.app.state.container


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    state: AppState = request.app.state.container
    async with state.db.session() as session:
        yield session
