"""Implementação de ``Engine`` baseada no ComfyUI."""

from __future__ import annotations

import asyncio
import contextlib
import inspect
import logging
from datetime import UTC, datetime
from typing import Any

from app.config import Settings
from app.engine.base import (
    Engine,
    EngineHealth,
    GenerationSpec,
    ImageResult,
    ProgressCallback,
    is_cancelled,
)
from app.engine.comfy_client import ComfyClient
from app.engine.workflows import workflow_registry
from app.engine.workflows.sd15_txt2img import (
    NODE_HIRES_SAMPLER,
    NODE_SAMPLER,
    WORKFLOW_VERSION,
)
from app.exceptions import (
    EngineError,
    EngineGenerationError,
    GenerationCancelledError,
    UnsupportedModelError,
)

logger = logging.getLogger(__name__)

OUTPUT_NODE_ID = "7"


def humanize_comfy_error(message: str) -> str:
    """Transforma erros comuns do ComfyUI em mensagens acionáveis em português."""
    text = (message or "").strip()
    lowered = text.lower()
    if "out of memory" in lowered or "outofmemory" in lowered:
        return (
            "VRAM insuficiente na GPU. Tente uma resolução menor (por exemplo, 512 × 512) "
            "ou feche outros programas que estejam usando a placa de vídeo."
        )
    if "no module named" in lowered:
        return f"O ComfyUI relatou uma dependência ausente: {text}"
    if ("vae_name" in lowered or "vae" in lowered.split()) and any(
        token in lowered for token in ("not found", "not in", "does not exist")
    ):
        return (
            "O VAE selecionado não foi encontrado pelo ComfyUI. "
            "Verifique a pasta models/vae ou use o VAE embutido."
        )
    if ("upscale" in lowered or "model_name" in lowered) and any(
        token in lowered for token in ("not found", "not in", "does not exist")
    ):
        return (
            "O modelo de upscale selecionado não foi encontrado pelo ComfyUI. "
            "Verifique a pasta models/upscale_models."
        )
    if "checkpoint" in lowered and any(
        token in lowered for token in ("not found", "does not exist", "not in")
    ):
        return (
            "O modelo selecionado não foi encontrado pelo ComfyUI. "
            "Verifique a pasta de checkpoints e reinicie o ComfyUI."
        )
    if not text:
        return "O ComfyUI não informou detalhes sobre a falha na geração."
    return f"Falha na geração no ComfyUI: {text}"


class ComfyEngine(Engine):
    def __init__(self, settings: Settings, client: ComfyClient | None = None) -> None:
        self.settings = settings
        self.client = client or ComfyClient(
            settings.comfyui_url, health_timeout=settings.engine_health_timeout_seconds
        )

    async def start(self) -> None:
        await self.client.start()

    async def close(self) -> None:
        await self.client.close()

    async def health(self) -> EngineHealth:
        try:
            info = await self.client.health()
        except EngineError as exc:
            return EngineHealth(online=False, url=self.settings.comfyui_url, error=str(exc))
        except Exception as exc:
            logger.exception("Erro inesperado ao verificar saúde do ComfyUI")
            return EngineHealth(
                online=False,
                url=self.settings.comfyui_url,
                error=f"Erro inesperado ao verificar o ComfyUI: {exc}",
            )
        return EngineHealth(
            online=True,
            url=self.settings.comfyui_url,
            version=info.version,
            device_name=info.device_name,
            vram_total_mb=info.vram_total_mb,
            vram_free_mb=info.vram_free_mb,
            checked_at=datetime.now(UTC),
        )

    async def interrupt(self) -> None:
        try:
            await self.client.interrupt()
        except EngineError as exc:
            logger.warning("Não foi possível interromper o ComfyUI: %s", exc)

    async def generate(
        self,
        spec: GenerationSpec,
        *,
        on_progress: ProgressCallback | None = None,
        cancel_event: asyncio.Event | None = None,
    ) -> ImageResult:
        template = workflow_registry.resolve(spec.mode, spec.model_family)
        if template is None:
            raise UnsupportedModelError(
                f"Não há workflow disponível para o modo '{spec.mode}' e a família "
                f"de modelo '{spec.model_family}'."
            )
        workflow = template.builder(spec)
        if is_cancelled(cancel_event):
            raise GenerationCancelledError("Geração cancelada antes do envio.")

        prompt_id = await self.client.submit(workflow)
        loop = asyncio.get_running_loop()
        started_at = loop.time()
        last_progress: tuple[int, int] | None = None
        total_steps = spec.steps + (spec.hires_steps if spec.hires_fix else 0)
        try:
            while True:
                if is_cancelled(cancel_event):
                    await self.interrupt()
                    raise GenerationCancelledError("Geração cancelada pelo usuário.")
                if loop.time() - started_at > self.settings.generation_timeout_seconds:
                    await self.interrupt()
                    raise EngineGenerationError(
                        "A geração excedeu o tempo limite e foi interrompida. "
                        "Tente reduzir a resolução ou os steps."
                    )

                progress = self._combined_progress(spec, prompt_id)
                if progress is not None and progress != last_progress:
                    last_progress = progress
                    if on_progress is not None:
                        result = on_progress(*progress)
                        if inspect.isawaitable(result):
                            await result

                history = await self.client.get_history(prompt_id)
                entry = history.get(prompt_id) if isinstance(history, dict) else None
                if entry:
                    status = entry.get("status") or {}
                    status_str = status.get("status_str")
                    outputs = entry.get("outputs") or {}
                    if status_str == "error":
                        if is_cancelled(cancel_event):
                            raise GenerationCancelledError("Geração cancelada pelo usuário.")
                        message = self._extract_error(entry, self.client.ws_error(prompt_id))
                        raise EngineGenerationError(humanize_comfy_error(message))
                    image_ref = self._find_output_image(outputs)
                    if image_ref is not None:
                        data = await self.client.get_image(
                            image_ref["filename"],
                            image_ref.get("subfolder", ""),
                            image_ref.get("type", "output"),
                        )
                        if on_progress is not None:
                            result = on_progress(total_steps, total_steps)
                            if inspect.isawaitable(result):
                                await result
                        return ImageResult(
                            data=data,
                            seed=spec.seed,
                            prompt_id=prompt_id,
                            meta={
                                "prompt_id": prompt_id,
                                "comfy_filename": image_ref["filename"],
                                "comfy_subfolder": image_ref.get("subfolder", ""),
                                "workflow_version": WORKFLOW_VERSION,
                                "vae": spec.vae,
                                "clip_skip": spec.clip_skip,
                                "loras": [
                                    {
                                        "name": lora.name,
                                        "strength_model": lora.strength_model,
                                        "strength_clip": lora.strength_clip,
                                    }
                                    for lora in spec.loras
                                ],
                                "hires_fix": spec.hires_fix,
                                "upscale_factor": spec.upscale_factor,
                                "upscaler": spec.upscaler,
                            },
                        )
                    if status.get("completed"):
                        raise EngineGenerationError(
                            "O ComfyUI concluiu a execução, mas nenhuma imagem foi produzida."
                        )

                await self._sleep_or_cancel(
                    self.settings.engine_poll_interval_seconds, cancel_event
                )
        finally:
            self.client.clear_prompt_state(prompt_id)

    def _combined_progress(
        self, spec: GenerationSpec, prompt_id: str
    ) -> tuple[int, int] | None:
        """Converte o progresso por nó do ComfyUI em passos acumulados (base + hires)."""
        if spec.hires_fix:
            total = spec.steps + spec.hires_steps
            first = self.client.node_progress(prompt_id, NODE_SAMPLER)
            second = self.client.node_progress(prompt_id, NODE_HIRES_SAMPLER)
            if first is None and second is None:
                return None
            first_value = min(first[0], spec.steps) if first is not None else 0
            second_value = min(second[0], spec.hires_steps) if second is not None else 0
            if second_value > 0:
                # A segunda passada só começa depois que a primeira termina.
                first_value = spec.steps
            combined = min(total, first_value + second_value)
            return combined, total
        progress = self.client.node_progress(prompt_id, NODE_SAMPLER)
        if progress is None:
            progress = self.client.latest_progress(prompt_id)
        if progress is None:
            return None
        return min(progress[0], spec.steps), spec.steps

    @staticmethod
    async def _sleep_or_cancel(seconds: float, cancel_event: asyncio.Event | None) -> None:
        if cancel_event is None:
            await asyncio.sleep(seconds)
            return
        with contextlib.suppress(TimeoutError):
            await asyncio.wait_for(cancel_event.wait(), timeout=seconds)

    @staticmethod
    def _find_output_image(outputs: dict[str, Any]) -> dict[str, Any] | None:
        if not isinstance(outputs, dict):
            return None
        ordered_nodes = [OUTPUT_NODE_ID, *(node for node in outputs if node != OUTPUT_NODE_ID)]
        for node_id in ordered_nodes:
            node_output = outputs.get(node_id)
            if not isinstance(node_output, dict):
                continue
            images = node_output.get("images")
            if not isinstance(images, list):
                continue
            for preferred_type in ("output", None):
                for image in images:
                    if not isinstance(image, dict) or not image.get("filename"):
                        continue
                    image_type = image.get("type", "output")
                    if preferred_type is None or image_type == preferred_type:
                        return image
        return None

    @staticmethod
    def _extract_error(entry: dict[str, Any], ws_error: str | None) -> str:
        status = entry.get("status") or {}
        for item in status.get("messages") or []:
            if isinstance(item, (list, tuple)) and len(item) >= 2 and item[0] == "execution_error":
                payload = item[1]
                if isinstance(payload, dict):
                    message = payload.get("exception_message")
                    if message:
                        return str(message)
        if ws_error:
            return ws_error
        return "O ComfyUI reportou um erro durante a execução."
