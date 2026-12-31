"""Cliente HTTP + WebSocket de baixo nível para a API do ComfyUI."""

from __future__ import annotations

import asyncio
import json
import logging
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlencode, urlparse, urlunparse
from uuid import uuid4

import httpx

from app.exceptions import EngineError, EngineUnavailableError

try:  # websockets >= 13
    from websockets.asyncio.client import connect as ws_connect
except ImportError:  # pragma: no cover - compatibilidade com versões antigas
    from websockets import connect as ws_connect  # type: ignore[no-redef]

logger = logging.getLogger(__name__)

MAX_TRACKED_PROGRESS = 32


@dataclass(frozen=True)
class ComfyHealth:
    version: str | None
    device_name: str | None
    vram_total_mb: int | None
    vram_free_mb: int | None


def _bytes_to_mb(value: Any) -> int | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        return int(float(value) // (1024 * 1024))
    except (TypeError, ValueError):
        return None


class ComfyClient:
    """Fala com o ComfyUI em http://host:porta.

    - Requisições REST via httpx (health, /prompt, /history, /view, /interrupt, /free).
    - WebSocket em segundo plano para capturar progresso por step e nó atual em tempo real.
      A correção nunca depende do WebSocket: o engine também consulta /history.
    """

    def __init__(
        self,
        base_url: str,
        client_id: str | None = None,
        *,
        health_timeout: float = 8.0,
        request_timeout: float = 30.0,
        http_transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.base_url = base_url.rstrip("/")
        self.client_id = client_id or uuid4().hex
        self._health_timeout = health_timeout
        self._request_timeout = request_timeout
        self._http_transport = http_transport
        self._http: httpx.AsyncClient | None = None
        self._ws_task: asyncio.Task[None] | None = None
        self._closed = False
        self._active_prompt_id: str | None = None
        self._progress: dict[str, tuple[int, int]] = {}
        self._progress_by_node: dict[str, dict[str, tuple[int, int]]] = {}
        self._executing_node: dict[str, str | None] = {}
        self._ws_errors: dict[str, str] = {}

    # ------------------------------------------------------------------ ciclo de vida
    async def start(self) -> None:
        self._closed = False
        self._ensure_http()
        if self._ws_task is None or self._ws_task.done():
            self._ws_task = asyncio.create_task(self._ws_loop(), name="shadow-comfy-ws-listener")

    async def close(self) -> None:
        self._closed = True
        if self._ws_task is not None:
            self._ws_task.cancel()
            await asyncio.gather(self._ws_task, return_exceptions=True)
            self._ws_task = None
        if self._http is not None:
            await self._http.aclose()
            self._http = None

    def _ensure_http(self) -> httpx.AsyncClient:
        if self._http is None or self._http.is_closed:
            timeout = httpx.Timeout(self._request_timeout, connect=5.0)
            self._http = httpx.AsyncClient(
                base_url=self.base_url, timeout=timeout, transport=self._http_transport
            )
        return self._http

    # ------------------------------------------------------------------ REST
    async def health(self) -> ComfyHealth:
        http = self._ensure_http()
        try:
            response = await http.get("/api/system_stats", timeout=self._health_timeout)
        except httpx.HTTPError as exc:
            logger.debug("ComfyUI indisponível em %s: %s", self.base_url, exc)
            raise EngineUnavailableError(
                f"Não foi possível conectar ao ComfyUI em {self.base_url}. "
                "Verifique se o motor está em execução."
            ) from exc
        if response.status_code != 200:
            raise EngineUnavailableError(
                f"O ComfyUI respondeu com HTTP {response.status_code} em /api/system_stats."
            )
        try:
            payload = response.json()
        except ValueError as exc:
            raise EngineUnavailableError(
                "Resposta inválida do ComfyUI em /api/system_stats."
            ) from exc
        system = payload.get("system") or {}
        devices = payload.get("devices") or []
        device = devices[0] if devices and isinstance(devices[0], dict) else {}
        return ComfyHealth(
            version=system.get("comfyui_version"),
            device_name=device.get("name"),
            vram_total_mb=_bytes_to_mb(device.get("vram_total")),
            vram_free_mb=_bytes_to_mb(device.get("vram_free")),
        )

    async def submit(self, workflow: dict[str, Any]) -> str:
        http = self._ensure_http()
        try:
            response = await http.post(
                "/api/prompt", json={"prompt": workflow, "client_id": self.client_id}
            )
        except httpx.HTTPError as exc:
            raise EngineUnavailableError(
                "Falha de comunicação com o ComfyUI ao enviar a geração. "
                "Verifique se o motor continua em execução."
            ) from exc
        if response.status_code >= 400:
            raise EngineError(self._format_prompt_error(response))
        try:
            payload = response.json()
        except ValueError as exc:
            raise EngineError("Resposta inválida do ComfyUI em /api/prompt.") from exc
        prompt_id = payload.get("prompt_id")
        if not prompt_id:
            node_errors = payload.get("node_errors")
            if node_errors:
                raise EngineError(self._format_prompt_error(response))
            raise EngineError("O ComfyUI não retornou o identificador da geração (prompt_id).")
        self._active_prompt_id = str(prompt_id)
        return str(prompt_id)

    async def get_history(self, prompt_id: str) -> dict[str, Any]:
        http = self._ensure_http()
        history_timeout = min(self._request_timeout, 15.0)
        try:
            response = await http.get(f"/api/history/{prompt_id}", timeout=history_timeout)
        except httpx.HTTPError as exc:
            raise EngineUnavailableError(
                "Falha de comunicação com o ComfyUI durante o acompanhamento da geração."
            ) from exc
        if response.status_code != 200:
            raise EngineUnavailableError(
                f"O ComfyUI respondeu com HTTP {response.status_code} em /api/history."
            )
        try:
            payload = response.json()
        except ValueError:
            return {}
        return payload if isinstance(payload, dict) else {}

    async def get_image(
        self, filename: str, subfolder: str = "", folder_type: str = "output"
    ) -> bytes:
        http = self._ensure_http()
        params = {"filename": filename, "subfolder": subfolder, "type": folder_type}
        try:
            response = await http.get("/api/view", params=params)
        except httpx.HTTPError as exc:
            raise EngineUnavailableError("Falha ao baixar a imagem gerada do ComfyUI.") from exc
        if response.status_code != 200:
            raise EngineError(
                f"O ComfyUI não entregou a imagem '{filename}' (HTTP {response.status_code})."
            )
        return response.content

    async def interrupt(self) -> None:
        http = self._ensure_http()
        try:
            response = await http.post("/api/interrupt", timeout=10.0)
        except httpx.HTTPError as exc:
            raise EngineUnavailableError(
                "Não foi possível interromper a geração: ComfyUI indisponível."
            ) from exc
        if response.status_code >= 400:
            raise EngineError(f"O ComfyUI recusou a interrupção (HTTP {response.status_code}).")

    async def free_memory(self, *, unload_models: bool = False) -> None:
        """Pede ao ComfyUI para liberar tensores/caches intermediários (best-effort)."""
        http = self._ensure_http()
        try:
            await http.post(
                "/api/free",
                json={"unload_models": unload_models, "free_memory": True},
                timeout=5.0,
            )
        except httpx.HTTPError as exc:
            logger.debug("Não foi possível liberar cache intermediário no ComfyUI: %s", exc)

    async def upload_image(self, data: bytes, filename: str) -> str:
        """Envia imagem de entrada para /api/upload/image (img2img e upscale sob demanda)."""
        http = self._ensure_http()
        try:
            response = await http.post(
                "/api/upload/image",
                files={"image": (filename, data, "image/png")},
                data={"type": "input", "overwrite": "true"},
                timeout=15.0,
            )
        except httpx.HTTPError as exc:
            raise EngineUnavailableError(
                "Falha ao enviar a imagem de origem para o ComfyUI."
            ) from exc
        if response.status_code >= 400:
            raise EngineError(
                f"O ComfyUI recusou o envio da imagem de origem (HTTP {response.status_code})."
            )
        try:
            payload = response.json()
        except ValueError:
            return filename
        name = payload.get("name") if isinstance(payload, dict) else None
        subfolder = payload.get("subfolder") if isinstance(payload, dict) else ""
        if name and subfolder:
            return f"{subfolder}/{name}"
        return str(name or filename)

    def _format_prompt_error(self, response: httpx.Response) -> str:
        try:
            payload = response.json()
        except ValueError:
            return f"O ComfyUI rejeitou a solicitação (HTTP {response.status_code})."
        parts: list[str] = []
        error = payload.get("error")
        if isinstance(error, dict):
            message = error.get("message") or error.get("type") or "erro desconhecido"
            details = error.get("details")
            parts.append(f"{message}: {details}" if details else str(message))
        elif isinstance(error, str) and error:
            parts.append(error)
        node_errors = payload.get("node_errors")
        if isinstance(node_errors, dict):
            for node_id, node_error in node_errors.items():
                if not isinstance(node_error, dict):
                    continue
                for item in node_error.get("errors") or []:
                    if not isinstance(item, dict):
                        continue
                    message = item.get("message") or item.get("type")
                    details = item.get("details")
                    if message:
                        suffix = f" ({details})" if details else ""
                        parts.append(f"nó {node_id}: {message}{suffix}")
        detail = "; ".join(dict.fromkeys(parts)) or f"HTTP {response.status_code}"
        lowered = detail.lower()
        if "ckpt_name" in lowered and any(
            token in lowered for token in ("not in", "value not", "not found", "does not exist")
        ):
            detail = f"o modelo selecionado não foi encontrado pelo ComfyUI ({detail})"
        return f"O ComfyUI rejeitou o workflow: {detail}"

    # ------------------------------------------------------------------ progresso via WS
    def latest_progress(self, prompt_id: str) -> tuple[int, int] | None:
        return self._progress.get(prompt_id)

    def node_progress(self, prompt_id: str, node_id: str) -> tuple[int, int] | None:
        return self._progress_by_node.get(prompt_id, {}).get(node_id)

    def executing_node(self, prompt_id: str) -> str | None:
        return self._executing_node.get(prompt_id)

    def ws_error(self, prompt_id: str) -> str | None:
        return self._ws_errors.get(prompt_id)

    def clear_prompt_state(self, prompt_id: str) -> None:
        self._progress.pop(prompt_id, None)
        self._progress_by_node.pop(prompt_id, None)
        self._executing_node.pop(prompt_id, None)
        self._ws_errors.pop(prompt_id, None)

    def _ws_url(self) -> str:
        parsed = urlparse(self.base_url)
        scheme = "wss" if parsed.scheme == "https" else "ws"
        path = parsed.path.rstrip("/") + "/ws"
        query = urlencode({"clientId": self.client_id})
        return urlunparse((scheme, parsed.netloc, path, "", query, ""))

    async def _ws_loop(self) -> None:
        backoff = 1.0
        while not self._closed:
            try:
                async with ws_connect(
                    self._ws_url(),
                    max_size=None,
                    open_timeout=5,
                    ping_interval=20,
                    ping_timeout=20,
                ) as socket:
                    backoff = 1.0
                    async for raw in socket:
                        if isinstance(raw, bytes):
                            continue  # frames binários são previews opcionais
                        self._handle_ws_message(raw)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                logger.debug("WebSocket do ComfyUI indisponível (%s); tentando novamente.", exc)
            if self._closed:
                break
            try:
                await asyncio.sleep(backoff)
            except asyncio.CancelledError:
                raise
            if backoff < 5.0:
                backoff = min(backoff * 2, 5.0)

    def _handle_ws_message(self, raw: str) -> None:
        try:
            message = json.loads(raw)
        except (TypeError, ValueError):
            return
        if not isinstance(message, dict):
            return
        message_type = message.get("type")
        data = message.get("data")
        if not isinstance(data, dict):
            return

        if message_type == "executing":
            prompt_id = data.get("prompt_id") or self._active_prompt_id
            if not prompt_id:
                return
            node_id = data.get("node")
            self._remember(
                self._executing_node,
                str(prompt_id),
                str(node_id) if node_id is not None else None,
            )
        elif message_type == "progress":
            prompt_id = data.get("prompt_id") or self._active_prompt_id
            if not prompt_id:
                return
            try:
                value = int(data.get("value", 0))
                maximum = int(data.get("max", 0))
            except (TypeError, ValueError):
                return
            if maximum <= 0:
                return
            entry = (max(0, min(value, maximum)), maximum)
            self._remember(self._progress, str(prompt_id), entry)
            node_id = data.get("node")
            if node_id is None:
                node_id = data.get("node_id")
            if node_id is not None:
                bucket = self._progress_by_node.setdefault(str(prompt_id), {})
                self._remember(bucket, str(node_id), entry)
                self._remember(self._executing_node, str(prompt_id), str(node_id))
        elif message_type in ("execution_error", "execution_interrupted"):
            prompt_id = data.get("prompt_id") or self._active_prompt_id
            if not prompt_id:
                return
            if message_type == "execution_interrupted":
                text = "Geração interrompida."
            else:
                text = str(
                    data.get("exception_message")
                    or data.get("exception_type")
                    or "Erro desconhecido no ComfyUI."
                ).strip()
            self._remember(self._ws_errors, str(prompt_id), text)

    @staticmethod
    def _remember(store: dict[str, Any], key: str, value: Any) -> None:
        store[key] = value
        while len(store) > MAX_TRACKED_PROGRESS:
            store.pop(next(iter(store)))
