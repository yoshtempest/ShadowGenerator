"""Implementação de ``Engine`` baseada no ComfyUI."""

from __future__ import annotations

import asyncio
import contextlib
import inspect
import logging
from datetime import UTC, datetime
from typing import Any

from app.config import Settings
from app.domain import GenerationStage
from app.engine.base import (
    Engine,
    EngineHealth,
    GenerationSpec,
    ImageResult,
    ProgressCallback,
    StageCallback,
    is_cancelled,
)
from app.engine.comfy_client import ComfyClient
from app.engine.workflows import workflow_registry
from app.engine.workflows.image_upscale import UPSCALE_WORKFLOW_VERSION
from app.engine.workflows.sd15_txt2img import (
    IMG2IMG_WORKFLOW_VERSION,
    NODE_DECODE,
    NODE_HIRES_BASE_DECODE,
    NODE_HIRES_ENCODE,
    NODE_HIRES_SAMPLER,
    NODE_HIRES_UPSCALE,
    NODE_HIRES_UPSCALE_IMAGE,
    NODE_HIRES_UPSCALE_MODEL,
    NODE_HIRES_UPSCALE_SCALE,
    NODE_IMG2IMG_ENCODE,
    NODE_IMG2IMG_SCALE,
    NODE_LOAD_IMAGE,
    NODE_SAMPLER,
    NODE_SAVE,
    NODE_UPSCALE_IMAGE,
    NODE_UPSCALE_MODEL,
    NODE_UPSCALE_SCALE,
    WORKFLOW_VERSION,
)
from app.engine.workflows.sdxl_txt2img import SDXL_WORKFLOW_VERSION
from app.exceptions import (
    EngineError,
    EngineGenerationError,
    EngineUnavailableError,
    GenerationCancelledError,
    UnsupportedModelError,
)

logger = logging.getLogger(__name__)

OUTPUT_NODE_ID = NODE_SAVE

_NODE_TO_STAGE: dict[str, str] = {
    NODE_LOAD_IMAGE: GenerationStage.PREPARING.value,
    NODE_IMG2IMG_SCALE: GenerationStage.PREPARING.value,
    NODE_IMG2IMG_ENCODE: GenerationStage.PREPARING.value,
    NODE_SAMPLER: GenerationStage.BASE.value,
    NODE_HIRES_BASE_DECODE: GenerationStage.HIRES.value,
    NODE_HIRES_UPSCALE_MODEL: GenerationStage.HIRES.value,
    NODE_HIRES_UPSCALE_IMAGE: GenerationStage.HIRES.value,
    NODE_HIRES_UPSCALE_SCALE: GenerationStage.HIRES.value,
    NODE_HIRES_ENCODE: GenerationStage.HIRES.value,
    NODE_HIRES_UPSCALE: GenerationStage.HIRES.value,
    NODE_HIRES_SAMPLER: GenerationStage.HIRES.value,
    NODE_DECODE: GenerationStage.VAE.value,
    NODE_UPSCALE_MODEL: GenerationStage.UPSCALE.value,
    NODE_UPSCALE_IMAGE: GenerationStage.UPSCALE.value,
    NODE_UPSCALE_SCALE: GenerationStage.UPSCALE.value,
    NODE_SAVE: GenerationStage.SAVING.value,
}


def _workflow_version_for(spec: GenerationSpec) -> str:
    if spec.mode == "upscale":
        return UPSCALE_WORKFLOW_VERSION
    if spec.model_family == "sdxl":
        return SDXL_WORKFLOW_VERSION
    if spec.mode == "img2img":
        return IMG2IMG_WORKFLOW_VERSION
    return WORKFLOW_VERSION


def humanize_comfy_error(message: str) -> str:
    """Transforma erros comuns do ComfyUI em mensagens acionáveis em português."""
    text = (message or "").strip()
    lowered = text.lower()
    if "out of memory" in lowered or "outofmemory" in lowered:
        return (
            "VRAM insuficiente na GPU (ou RAM esgotada) durante a geração. Reduza a resolução, "
            "diminua os passos ou desative o Hires fix/upscale e feche programas pesados."
        )
    if (
        "cannot allocate memory" in lowered
        or "bad_alloc" in lowered
        or "memoryerror" in lowered
    ):
        return (
            "Memória RAM insuficiente durante a geração. Reduza a resolução, desative o "
            "Hires fix/upscale e feche outros programas."
        )
    if "cuda error" in lowered or "cublas" in lowered or "cudnn" in lowered:
        return (
            "A GPU relatou um erro de CUDA durante a geração. Tente reduzir a resolução "
            f"ou reiniciar o motor ComfyUI. Detalhe: {text}"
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

    async def free_memory(self) -> None:
        await self.client.free_memory(unload_models=False)

    async def upload_image(self, data: bytes, filename: str) -> str:
        return await self.client.upload_image(data, filename)

    async def generate(
        self,
        spec: GenerationSpec,
        *,
        on_progress: ProgressCallback | None = None,
        on_stage: StageCallback | None = None,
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

        await self._emit_stage(on_stage, GenerationStage.PREPARING.value, None)
        prompt_id = await self.client.submit(workflow)
        loop = asyncio.get_running_loop()
        started_at = loop.time()
        last_activity_at = started_at
        last_progress: tuple[int, int] | None = None
        last_stage: str = GenerationStage.PREPARING.value
        last_node: str | None = None
        consecutive_history_errors = 0
        total_steps = spec.steps + (spec.hires_steps if spec.hires_fix else 0)
        stall_timeout = max(0.05, float(self.settings.generation_stall_timeout_seconds))
        generation_timeout = max(0.05, float(self.settings.generation_timeout_seconds))

        try:
            while True:
                if is_cancelled(cancel_event):
                    await self.interrupt()
                    raise GenerationCancelledError("Geração cancelada pelo usuário.")

                now = loop.time()
                if now - started_at > generation_timeout:
                    await self.interrupt()
                    raise EngineGenerationError(
                        "A geração excedeu o tempo limite (possível sobrecarga de memória/GPU) "
                        "e foi interrompida. Reduza a resolução, os passos ou desative o "
                        "Hires/upscale."
                    )
                if now - last_activity_at > stall_timeout:
                    await self.interrupt()
                    raise EngineGenerationError(
                        "A geração ficou sem progresso por muito tempo (possível falta de "
                        "memória/OOM) e foi interrompida. Reduza a resolução, os passos ou "
                        "desative o Hires/upscale."
                    )

                progress = self._combined_progress(spec, prompt_id)
                if progress is not None and progress != last_progress:
                    last_progress = progress
                    last_activity_at = now
                    if on_progress is not None:
                        result = on_progress(*progress)
                        if inspect.isawaitable(result):
                            await result

                current_node = self.client.executing_node(prompt_id)
                if current_node != last_node:
                    last_node = current_node
                    last_activity_at = now

                inferred_stage = self._infer_stage(spec, prompt_id, progress, current_node)
                if inferred_stage != last_stage:
                    last_stage = inferred_stage
                    last_activity_at = now
                    await self._emit_stage(on_stage, inferred_stage, None)

                try:
                    history = await self.client.get_history(prompt_id)
                    consecutive_history_errors = 0
                except EngineUnavailableError:
                    consecutive_history_errors += 1
                    if is_cancelled(cancel_event):
                        await self.interrupt()
                        raise GenerationCancelledError("Geração cancelada pelo usuário.") from None
                    if consecutive_history_errors >= 12 and (now - last_activity_at) > 30.0:
                        raise EngineGenerationError(
                            "O ComfyUI deixou de responder durante a geração (possível "
                            "OOM/travamento). Verifique .run/comfyui.log e reduza a resolução "
                            "ou passos."
                        ) from None
                    await self._sleep_or_cancel(
                        min(2.0, self.settings.engine_poll_interval_seconds * 2), cancel_event
                    )
                    continue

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
                        if is_cancelled(cancel_event):
                            raise GenerationCancelledError("Geração cancelada pelo usuário.")
                        if last_stage != GenerationStage.SAVING.value:
                            last_stage = GenerationStage.SAVING.value
                            await self._emit_stage(on_stage, GenerationStage.SAVING.value, None)
                        data = await self.client.get_image(
                            image_ref["filename"],
                            image_ref.get("subfolder", ""),
                            image_ref.get("type", "output"),
                        )
                        if is_cancelled(cancel_event):
                            raise GenerationCancelledError("Geração cancelada pelo usuário.")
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
                                "workflow_version": _workflow_version_for(spec),
                                "vae": spec.vae,
                                "tiled_vae": workflow.get(NODE_DECODE, {}).get("class_type")
                                == "VAEDecodeTiled",
                                "hires_mode": (
                                    "pixel"
                                    if NODE_HIRES_UPSCALE_IMAGE in workflow
                                    else ("latent" if NODE_HIRES_UPSCALE in workflow else "off")
                                ),
                                "detail_enhance": spec.detail_enhance,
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

    def _infer_stage(
        self,
        spec: GenerationSpec,
        prompt_id: str,
        progress: tuple[int, int] | None,
        current_node: str | None,
    ) -> str:
        if current_node and current_node in _NODE_TO_STAGE:
            return _NODE_TO_STAGE[current_node]
        if progress is None:
            return GenerationStage.PREPARING.value
        current, total = progress
        if total > 0 and current >= total:
            if spec.upscale_factor > 0 and current_node in (
                NODE_UPSCALE_MODEL,
                NODE_UPSCALE_IMAGE,
                NODE_UPSCALE_SCALE,
            ):
                return GenerationStage.UPSCALE.value
            return GenerationStage.VAE.value
        if spec.hires_fix and current >= spec.steps:
            return GenerationStage.HIRES.value
        if current > 0:
            return GenerationStage.BASE.value
        return GenerationStage.PREPARING.value

    @staticmethod
    async def _emit_stage(
        on_stage: StageCallback | None, stage: str, detail: str | None
    ) -> None:
        if on_stage is None:
            return
        result = on_stage(stage, detail)
        if inspect.isawaitable(result):
            await result

    def _combined_progress(
        self, spec: GenerationSpec, prompt_id: str
    ) -> tuple[int, int] | None:
        """Converte o progresso por nó do ComfyUI em passos acumulados (base + hires)."""
        if spec.mode == "upscale":
            if spec.refine:
                refine_prog = self.client.node_progress(prompt_id, NODE_HIRES_SAMPLER)
                if refine_prog is not None:
                    return min(refine_prog[0], spec.steps), spec.steps
            return self.client.latest_progress(prompt_id)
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
