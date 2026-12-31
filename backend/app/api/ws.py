"""Canal WebSocket para progresso e atualizações em tempo real."""

from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from app.state import AppState

logger = logging.getLogger(__name__)

router = APIRouter()

HEARTBEAT_SECONDS = 20.0


@router.websocket("/ws")
async def websocket_events(websocket: WebSocket) -> None:
    await websocket.accept()
    state: AppState = websocket.app.state.container
    queue = state.events.subscribe()

    async def sender() -> None:
        try:
            await websocket.send_json(
                {
                    "type": "hello",
                    "data": {"version": state.settings.version},
                }
            )
            while True:
                try:
                    event = await asyncio.wait_for(queue.get(), timeout=HEARTBEAT_SECONDS)
                except TimeoutError:
                    event = {
                        "type": "heartbeat",
                        "data": {"ts": datetime.now(UTC).isoformat()},
                    }
                await websocket.send_json(event)
        except (WebSocketDisconnect, RuntimeError, ConnectionError, OSError):
            pass
        except Exception as exc:
            logger.debug("Envio WebSocket encerrado: %s", exc)

    async def receiver() -> None:
        try:
            while True:
                message = await websocket.receive()
                if message.get("type") == "websocket.disconnect":
                    break
        except (WebSocketDisconnect, RuntimeError, ConnectionError, OSError):
            pass
        except Exception as exc:
            logger.debug("Recebimento WebSocket encerrado: %s", exc)

    send_task = asyncio.create_task(sender(), name="shadow-ws-sender")
    receive_task = asyncio.create_task(receiver(), name="shadow-ws-receiver")
    try:
        done, pending = await asyncio.wait(
            {send_task, receive_task}, return_when=asyncio.FIRST_COMPLETED
        )
        for task in pending:
            task.cancel()
        await asyncio.gather(*pending, return_exceptions=True)
        for task in done:
            exception = task.exception() if not task.cancelled() else None
            if exception is not None:
                logger.debug("Conexão WebSocket encerrada: %s", exception)
    except asyncio.CancelledError:
        return
    finally:
        state.events.unsubscribe(queue)
        for task in (send_task, receive_task):
            if not task.done():
                task.cancel()
