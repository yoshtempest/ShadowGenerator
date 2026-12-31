"""Fila de gerações com um worker único (uma GPU), progresso por estágios e histerese."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import secrets
from collections import deque
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import Settings
from app.constants import (
    DEFAULT_HIRES_STEPS,
    MAX_OUTPUT_DIMENSION,
    MAX_OUTPUT_PIXELS,
    MAX_SEED,
    STANDALONE_UPSCALE_MAX_DIMENSION_LOW,
    STANDALONE_UPSCALE_MAX_PIXELS_LOW,
)
from app.database import Database
from app.db_models import Generation, Image, new_uuid, utcnow
from app.domain import ACTIVE_STATUSES, GenerationStage, GenerationStatus, stage_label
from app.engine.base import Engine, EngineHealth, GenerationSpec, LoraConfig
from app.exceptions import (
    ConflictError,
    EngineError,
    GenerationCancelledError,
    NotFoundError,
    ShadowError,
)
from app.quality import (
    ProfileLimits,
    clamp_output_dimensions,
    compute_render_plan,
    estimate_generation_cost,
    limits_for_profile,
    should_use_tiled_vae,
)
from app.schemas import (
    EngineStatusOut,
    GenerationOut,
    GenerationRequest,
    ImageOut,
    ModelInfoOut,
    QueueStatsOut,
    UpscaleImageRequest,
)
from app.services.events import EventBus
from app.services.models import ModelCatalog
from app.services.storage import ImageStorage
from app.services.tempest_search import TempestSearchService
from app.styles import compose_negative_prompt, compose_prompt
from app.system_info import read_host_memory

logger = logging.getLogger(__name__)


def compute_stage_progress(
    *,
    stage: str,
    step_in_image: int,
    base_steps: int,
    hires_fix: bool,
    hires_steps: int,
    upscale_factor: int,
) -> float:
    """Calcula a porcentagem dentro de uma imagem (0..99), reservando 100% para pós-save."""
    has_upscale = upscale_factor > 0
    if stage == GenerationStage.QUEUED.value:
        return 0.0
    if stage == GenerationStage.RESEARCHING.value:
        return 1.0
    if stage == GenerationStage.PREPARING.value:
        return 2.0
    if stage == GenerationStage.SAVING.value:
        return 99.0
    if stage == GenerationStage.COMPLETED.value:
        return 100.0

    if hires_fix and has_upscale:
        base_end, hires_end, vae_pct, upscale_pct = 50.0, 90.0, 93.0, 97.0
    elif hires_fix:
        base_end, hires_end, vae_pct, upscale_pct = 50.0, 90.0, 95.0, 97.0
    elif has_upscale:
        base_end, hires_end, vae_pct, upscale_pct = 80.0, 80.0, 88.0, 95.0
    else:
        base_end, hires_end, vae_pct, upscale_pct = 90.0, 90.0, 95.0, 97.0

    if stage == GenerationStage.VAE.value:
        return vae_pct
    if stage == GenerationStage.UPSCALE.value:
        return upscale_pct
    if stage == GenerationStage.HIRES.value and hires_fix:
        hires_done = max(0, min(hires_steps, step_in_image - base_steps))
        ratio = hires_done / max(1, hires_steps)
        return round(base_end + ratio * (hires_end - base_end), 1)
    # Difusão base (ou fallback)
    base_done = max(0, min(base_steps, step_in_image))
    ratio = base_done / max(1, base_steps)
    return round(2.0 + ratio * (base_end - 2.0), 1)


def _with_params(generation: Generation, **updates: Any) -> dict[str, Any]:
    current = dict(generation.params) if isinstance(generation.params, dict) else {}
    current.update(updates)
    generation.params = current
    return current


class GenerationQueue:
    """Orquestra a fila, o worker e o monitor de saúde do ComfyUI."""

    def __init__(
        self,
        *,
        settings: Settings,
        db: Database,
        engine: Engine,
        storage: ImageStorage,
        events: EventBus,
        catalog: ModelCatalog,
        tempest: TempestSearchService | None = None,
    ) -> None:
        self.settings = settings
        self.db = db
        self.engine = engine
        self.storage = storage
        self.events = events
        self.catalog = catalog
        self.tempest = tempest

        self._pending: deque[str] = deque()
        self._wake = asyncio.Event()
        self._worker_task: asyncio.Task[None] | None = None
        self._monitor_task: asyncio.Task[None] | None = None
        self._cancel_events: dict[str, asyncio.Event] = {}
        self._current_job_id: str | None = None
        self._stopping = False
        self._engine_status: EngineStatusOut | None = None
        self._health_lock = asyncio.Lock()
        self._consecutive_health_failures = 0
        self._job_started_monotonic: float | None = None
        self._last_vram_total_mb: int | None = None

    # ------------------------------------------------------------------ ciclo de vida
    async def start(self) -> None:
        self._stopping = False
        await self._recover()
        self._worker_task = asyncio.create_task(
            self._worker_loop(), name="shadow-generation-worker"
        )
        self._monitor_task = asyncio.create_task(
            self._monitor_engine(), name="shadow-engine-monitor"
        )

    async def stop(self) -> None:
        self._stopping = True
        self._wake.set()
        if self._current_job_id is not None:
            try:
                await self.engine.interrupt()
            except Exception:
                logger.debug("Falha ao interromper o motor durante o desligamento.", exc_info=True)
        if self._monitor_task is not None:
            self._monitor_task.cancel()
            await asyncio.gather(self._monitor_task, return_exceptions=True)
            self._monitor_task = None
        if self._worker_task is not None:
            self._worker_task.cancel()
            await asyncio.gather(self._worker_task, return_exceptions=True)
            self._worker_task = None

    async def _recover(self) -> None:
        """Reprograma jobs enfileirados e marca execuções interrompidas por reinício."""
        async with self.db.session() as session:
            running = (
                (
                    await session.execute(
                        select(Generation)
                        .options(selectinload(Generation.images))
                        .where(Generation.status == GenerationStatus.RUNNING)
                    )
                )
                .scalars()
                .all()
            )
            now = utcnow()
            for generation in running:
                generation.status = GenerationStatus.FAILED
                generation.error = "A geração foi interrompida porque o servidor foi reiniciado."
                generation.completed_at = now
                if generation.progress >= 100.0 and not generation.images:
                    generation.progress = 0.0
                elif generation.progress >= 100.0:
                    generation.progress = 99.0
                _with_params(generation, stage=GenerationStage.FAILED.value)
            queued_ids = (
                (
                    await session.execute(
                        select(Generation.id)
                        .where(Generation.status == GenerationStatus.QUEUED)
                        .order_by(Generation.created_at)
                    )
                )
                .scalars()
                .all()
            )
            await session.commit()
        for job_id in queued_ids:
            if job_id not in self._pending:
                self._pending.append(job_id)
        if self._pending:
            self._wake.set()

    # ------------------------------------------------------------------ consulta
    def queue_stats(self) -> QueueStatsOut:
        return QueueStatsOut(
            queued=len(self._pending), running=1 if self._current_job_id is not None else 0
        )

    def active_limits(self) -> ProfileLimits:
        profile = self.settings.active_memory_profile(vram_total_mb=self._last_vram_total_mb)
        return limits_for_profile(profile)

    def position_of(self, job_id: str) -> int | None:
        try:
            return self._pending.index(job_id) + 1
        except ValueError:
            return None

    async def check_engine_health(self) -> EngineStatusOut:
        """Verifica saúde do motor com single-flight lock, histerese e estado ocupado."""
        async with self._health_lock:
            health: EngineHealth = await self.engine.health()
            previous = self._engine_status
            is_busy = self._current_job_id is not None
            loop = asyncio.get_running_loop()

            if health.online:
                self._consecutive_health_failures = 0
                if health.vram_total_mb is not None:
                    self._last_vram_total_mb = health.vram_total_mb
                status = EngineStatusOut(
                    online=True,
                    busy=is_busy,
                    consecutive_failures=0,
                    url=health.url,
                    version=health.version,
                    device_name=health.device_name,
                    vram_total_mb=health.vram_total_mb,
                    vram_free_mb=health.vram_free_mb,
                    error=None,
                    checked_at=health.checked_at,
                )
            else:
                self._consecutive_health_failures += 1
                was_online = previous is not None and previous.online
                within_grace = (
                    is_busy
                    and self._job_started_monotonic is not None
                    and (loop.time() - self._job_started_monotonic)
                    < self.settings.engine_busy_grace_seconds
                )
                below_threshold = self._consecutive_health_failures < max(
                    1, self.settings.engine_offline_threshold
                )
                if was_online and (below_threshold or within_grace):
                    logger.debug(
                        "Health check do ComfyUI falhou (%d/%d) durante carga; "
                        "mantendo online/ocupado.",
                        self._consecutive_health_failures,
                        self.settings.engine_offline_threshold,
                    )
                    status = EngineStatusOut(
                        online=True,
                        busy=True if is_busy else previous.busy,
                        consecutive_failures=self._consecutive_health_failures,
                        url=previous.url,
                        version=previous.version,
                        device_name=previous.device_name,
                        vram_total_mb=previous.vram_total_mb,
                        vram_free_mb=previous.vram_free_mb,
                        error=None,
                        checked_at=health.checked_at,
                    )
                else:
                    status = EngineStatusOut(
                        online=False,
                        busy=False,
                        consecutive_failures=self._consecutive_health_failures,
                        url=health.url,
                        version=health.version,
                        device_name=health.device_name,
                        vram_total_mb=health.vram_total_mb,
                        vram_free_mb=health.vram_free_mb,
                        error=health.error,
                        checked_at=health.checked_at,
                    )

            self._engine_status = status
            if (
                previous is None
                or previous.online != status.online
                or previous.busy != status.busy
                or previous.version != status.version
                or previous.device_name != status.device_name
                or previous.vram_total_mb != status.vram_total_mb
            ):
                self.events.publish("engine.status", {"engine": status.model_dump(mode="json")})
            return status

    def _set_engine_busy(self, busy: bool) -> None:
        current = self._engine_status
        if current is None or not current.online or current.busy == busy:
            return
        updated = current.model_copy(update={"busy": busy})
        self._engine_status = updated
        self.events.publish("engine.status", {"engine": updated.model_dump(mode="json")})

    # ------------------------------------------------------------------ comandos
    async def enqueue(self, request: GenerationRequest, model: ModelInfoOut) -> GenerationOut:
        style = request.style
        final_prompt = compose_prompt(request.prompt, style)
        final_negative = compose_negative_prompt(request.negative_prompt, style)
        vae = self.catalog.resolve_vae(request.vae, model_family=model.family)
        upscaler = (
            self.catalog.resolve_upscaler(request.upscaler, style=style)
            if request.upscale_factor > 0
            else None
        )
        # Pixel-space Hires: usa upscaler instalado automaticamente (ou cai para latente).
        hires_upscaler: str | None = None
        effective_hires_mode = request.hires_mode
        if request.hires_fix and request.hires_mode != "latent":
            if upscaler:
                hires_upscaler = upscaler
                effective_hires_mode = "pixel"
            else:
                default_up = self.catalog.default_upscaler(style=style)
                if default_up:
                    hires_upscaler = default_up
                    effective_hires_mode = "pixel"
                else:
                    effective_hires_mode = "latent"
        elif request.hires_fix:
            effective_hires_mode = "latent"

        if request.mode == "img2img":
            if not request.source_image_id:
                raise NotFoundError("Imagem de origem não informada para img2img.")
            async with self.db.session() as check_session:
                source_img = await check_session.get(Image, request.source_image_id)
                if source_img is None or not self.storage.image_path(source_img).is_file():
                    raise NotFoundError("Imagem de origem não encontrada para img2img.")

        self.catalog.validate_loras([lora.name for lora in request.loras])
        loras = [lora.model_dump() for lora in request.loras]
        limits = self.active_limits()
        plan = compute_render_plan(
            request.width,
            request.height,
            hires_fix=request.hires_fix,
            hires_scale=request.hires_scale,
            upscale_factor=request.upscale_factor,
            limits=limits,
        )
        estimate = estimate_generation_cost(
            width=request.width,
            height=request.height,
            steps=request.steps,
            count=request.count,
            sampler=request.sampler,
            hires_fix=request.hires_fix,
            hires_scale=request.hires_scale,
            hires_steps=request.hires_steps,
            upscale_factor=request.upscale_factor,
            limits=limits,
        )
        per_image_steps = request.steps + (request.hires_steps if request.hires_fix else 0)
        params = {
            "style": style,
            "original_prompt": request.prompt,
            "original_negative_prompt": request.negative_prompt,
            "clip_skip": request.clip_skip,
            "vae": vae,
            "hires_fix": request.hires_fix,
            "hires_scale": request.hires_scale,
            "hires_denoise": request.hires_denoise,
            "hires_steps": request.hires_steps,
            "hires_mode": effective_hires_mode,
            "hires_upscaler": hires_upscaler,
            "detail_enhance": request.detail_enhance,
            "sharpen": request.sharpen,
            "web_search": request.web_search,
            "source_image_id": request.source_image_id,
            "denoise": request.denoise if request.mode == "img2img" else 1.0,
            "upscale_factor": request.upscale_factor,
            "upscaler": upscaler,
            "loras": loras,
            "stage": GenerationStage.QUEUED.value,
            "memory_profile": limits.profile,
            "render_plan": {
                "base_width": plan.base_width,
                "base_height": plan.base_height,
                "diffusion_width": plan.diffusion_width,
                "diffusion_height": plan.diffusion_height,
                "output_width": plan.output_width,
                "output_height": plan.output_height,
                "max_output_dimension": limits.max_output_dimension,
                "max_output_pixels": limits.max_output_pixels,
            },
            "metrics": {
                "estimated_seconds": estimate.estimated_seconds,
                "memory_profile": limits.profile,
                "stage_durations_s": {},
            },
        }
        async with self.db.session() as session:
            generation = Generation(
                status=GenerationStatus.QUEUED,
                mode=request.mode,
                prompt=final_prompt,
                negative_prompt=final_negative,
                model=model.name,
                width=request.width,
                height=request.height,
                count=request.count,
                seed=request.seed,
                steps=request.steps,
                cfg=request.cfg,
                sampler=request.sampler,
                scheduler=request.scheduler,
                progress=0.0,
                current_step=0,
                total_steps=per_image_steps * request.count,
                current_image=0,
                params=params,
            )
            session.add(generation)
            await session.commit()
            await session.refresh(generation, attribute_names=["images"])
            out = GenerationOut.from_db(generation, queue_position=len(self._pending) + 1)
        self._pending.append(generation.id)
        self._wake.set()
        self.events.publish("generation.created", {"generation": out.model_dump(mode="json")})
        self._publish_queue()
        return out

    async def enqueue_upscale(
        self, image_id: str, request: UpscaleImageRequest
    ) -> GenerationOut:
        """Enfileira um aprimoramento HD (upscale 2x/4x sob demanda) de uma imagem pronta."""
        async with self.db.session() as session:
            source = await session.get(
                Image, image_id, options=[selectinload(Image.generation)]
            )
            if source is None or source.generation is None:
                raise NotFoundError("Imagem não encontrada.")
            if not self.storage.image_path(source).is_file():
                raise NotFoundError("Arquivo da imagem de origem não encontrado no disco.")
            src_gen = source.generation
            src_params = src_gen.params if isinstance(src_gen.params, dict) else {}
            style = str(src_params.get("style", "none"))

        upscaler = self.catalog.resolve_upscaler(request.upscaler, style=style)
        model = self.catalog.find(src_gen.model) or self.catalog.resolve(None)
        vae = self.catalog.resolve_vae(
            str(src_params.get("vae", "auto")), model_family=model.family
        )
        limits = self.active_limits()
        max_dim = (
            STANDALONE_UPSCALE_MAX_DIMENSION_LOW
            if limits.profile == "low"
            else MAX_OUTPUT_DIMENSION
        )
        max_px = (
            STANDALONE_UPSCALE_MAX_PIXELS_LOW
            if limits.profile == "low"
            else MAX_OUTPUT_PIXELS
        )
        out_w, out_h = clamp_output_dimensions(
            source.width * request.upscale_factor,
            source.height * request.upscale_factor,
            max_dim=max_dim,
            max_pixels=max_px,
        )
        estimated_seconds = 14 if not request.refine else 38
        total_steps = request.steps if request.refine else 1
        params = {
            "style": style,
            "original_prompt": src_params.get("original_prompt", src_gen.prompt),
            "original_negative_prompt": src_params.get(
                "original_negative_prompt", src_gen.negative_prompt
            ),
            "clip_skip": int(src_params.get("clip_skip", 1)),
            "vae": vae,
            "hires_fix": False,
            "hires_scale": 1.0,
            "hires_denoise": request.denoise,
            "hires_steps": 0,
            "hires_mode": "off",
            "detail_enhance": "off",
            "sharpen": request.sharpen,
            "refine": request.refine,
            "denoise": request.denoise,
            "source_image_id": source.id,
            "upscale_factor": request.upscale_factor,
            "upscaler": upscaler,
            "loras": [],
            "stage": GenerationStage.QUEUED.value,
            "memory_profile": limits.profile,
            "render_plan": {
                "base_width": source.width,
                "base_height": source.height,
                "diffusion_width": out_w,
                "diffusion_height": out_h,
                "output_width": out_w,
                "output_height": out_h,
                "max_output_dimension": max_dim,
                "max_output_pixels": max_px,
            },
            "metrics": {
                "estimated_seconds": estimated_seconds,
                "memory_profile": limits.profile,
                "stage_durations_s": {},
            },
        }
        async with self.db.session() as session:
            generation = Generation(
                status=GenerationStatus.QUEUED,
                mode="upscale",
                prompt=src_gen.prompt,
                negative_prompt=src_gen.negative_prompt,
                model=model.name,
                width=source.width,
                height=source.height,
                count=1,
                seed=source.seed,
                steps=total_steps,
                cfg=src_gen.cfg,
                sampler=src_gen.sampler,
                scheduler=src_gen.scheduler,
                progress=0.0,
                current_step=0,
                total_steps=total_steps,
                current_image=0,
                params=params,
            )
            session.add(generation)
            await session.commit()
            await session.refresh(generation, attribute_names=["images"])
            out = GenerationOut.from_db(generation, queue_position=len(self._pending) + 1)
        self._pending.append(generation.id)
        self._wake.set()
        self.events.publish("generation.created", {"generation": out.model_dump(mode="json")})
        self._publish_queue()
        return out

    async def cancel(self, generation_id: str) -> GenerationOut:
        publish_updated = False
        interrupt_needed = False
        async with self.db.session() as session:
            generation = await session.get(
                Generation, generation_id, options=[selectinload(Generation.images)]
            )
            if generation is None:
                raise NotFoundError("Geração não encontrada.")
            if generation.status == GenerationStatus.QUEUED:
                with contextlib.suppress(ValueError):
                    self._pending.remove(generation_id)
                generation.status = GenerationStatus.CANCELLED
                generation.progress = 0.0
                generation.completed_at = utcnow()
                generation.error = None
                _with_params(generation, stage=GenerationStage.CANCELLED.value)
                await session.commit()
                out = GenerationOut.from_db(generation, queue_position=None)
                publish_updated = True
            elif (
                generation.status == GenerationStatus.RUNNING
                and self._current_job_id == generation_id
            ):
                cancel_event = self._cancel_events.get(generation_id)
                if cancel_event is not None:
                    cancel_event.set()
                out = GenerationOut.from_db(generation, queue_position=None)
                interrupt_needed = True
            else:
                raise ConflictError(
                    "Somente gerações na fila ou em andamento podem ser canceladas."
                )
        if interrupt_needed:
            await self._safe_interrupt()
        if publish_updated:
            self.events.publish("generation.updated", {"generation": out.model_dump(mode="json")})
            self._publish_queue()
        return out

    async def delete(self, generation_id: str) -> None:
        files: list[tuple[str, str | None]] = []
        image_ids: list[str] = []
        async with self.db.session() as session:
            generation = await session.get(
                Generation, generation_id, options=[selectinload(Generation.images)]
            )
            if generation is None:
                raise NotFoundError("Geração não encontrada.")
            if generation.status in ACTIVE_STATUSES:
                raise ConflictError(
                    "Não é possível excluir uma geração em andamento. Cancele-a primeiro."
                )
            for image in generation.images:
                files.append((image.filename, image.thumbnail_filename))
                image_ids.append(image.id)
            await session.delete(generation)
            await session.commit()
        await self._remove_files(files)
        self.events.publish("generation.deleted", {"id": generation_id, "image_ids": image_ids})

    async def delete_image(self, image_id: str) -> None:
        files: list[tuple[str, str | None]] = []
        events: list[tuple[str, dict]] = []
        async with self.db.session() as session:
            image = await session.get(Image, image_id)
            if image is None:
                raise NotFoundError("Imagem não encontrada.")
            generation_id = image.generation_id
            generation = await session.get(
                Generation, generation_id, options=[selectinload(Generation.images)]
            )
            if generation is not None and generation.status in ACTIVE_STATUSES:
                raise ConflictError(
                    "Aguarde a geração terminar (ou cancele) antes de excluir imagens."
                )
            files.append((image.filename, image.thumbnail_filename))
            if generation is None:
                await session.delete(image)
                await session.commit()
                events.append(("image.deleted", {"id": image_id, "generation_id": generation_id}))
            else:
                remaining = [item for item in generation.images if item.id != image_id]
                if remaining:
                    await session.delete(image)
                    await session.commit()
                    fresh = await session.get(
                        Generation,
                        generation_id,
                        options=[selectinload(Generation.images)],
                        populate_existing=True,
                    )
                    events.append(
                        ("image.deleted", {"id": image_id, "generation_id": generation_id})
                    )
                    if fresh is not None:
                        out = GenerationOut.from_db(fresh, queue_position=None)
                        events.append(
                            ("generation.updated", {"generation": out.model_dump(mode="json")})
                        )
                else:
                    await session.delete(generation)
                    await session.commit()
                    events.append(
                        ("image.deleted", {"id": image_id, "generation_id": generation_id})
                    )
                    events.append(
                        (
                            "generation.deleted",
                            {"id": generation_id, "image_ids": [image_id]},
                        )
                    )
        await self._remove_files(files)
        for event_type, data in events:
            self.events.publish(event_type, data)

    # ------------------------------------------------------------------ worker
    async def _worker_loop(self) -> None:
        while not self._stopping:
            job_id = await self._next_job()
            if job_id is None:
                break
            try:
                await self._process(job_id)
            except asyncio.CancelledError:
                self._current_job_id = None
                self._job_started_monotonic = None
                self._set_engine_busy(False)
                raise
            except Exception:
                logger.exception("Erro inesperado no worker ao processar %s", job_id)
                self._current_job_id = None
                self._job_started_monotonic = None
                self._set_engine_busy(False)
                self._publish_queue()

    async def _next_job(self) -> str | None:
        while not self._stopping:
            if self._pending:
                job_id = self._pending.popleft()
                self._current_job_id = job_id
                self._publish_queue()
                return job_id
            self._wake.clear()
            await self._wake.wait()
        return None

    async def _process(self, job_id: str) -> None:
        cancel_event = asyncio.Event()
        self._cancel_events[job_id] = cancel_event
        loop = asyncio.get_running_loop()
        self._job_started_monotonic = loop.time()
        self._set_engine_busy(True)
        heavy_job = False
        try:
            async with self.db.session() as session:
                generation = await session.get(
                    Generation, job_id, options=[selectinload(Generation.images)]
                )
                if generation is None or generation.status != GenerationStatus.QUEUED:
                    return

                stage_durations: dict[str, float] = {}
                stage_started_at = loop.time()
                current_stage = GenerationStage.PREPARING.value
                job_started_at = stage_started_at
                start_mem = read_host_memory()
                min_ram_available_mb = start_mem.ram_available_mb
                max_swap_used_mb = start_mem.swap_used_mb
                tiled_vae_used = False

                def record_stage_time(next_stage: str) -> None:
                    nonlocal current_stage, stage_started_at
                    now_t = loop.time()
                    elapsed_stage = max(0.0, now_t - stage_started_at)
                    if current_stage:
                        stage_durations[current_stage] = round(
                            stage_durations.get(current_stage, 0.0) + elapsed_stage, 2
                        )
                    current_stage = next_stage
                    stage_started_at = now_t

                def snapshot_memory() -> None:
                    nonlocal min_ram_available_mb, max_swap_used_mb
                    mem = read_host_memory()
                    if mem.ram_available_mb is not None and (
                        min_ram_available_mb is None
                        or mem.ram_available_mb < min_ram_available_mb
                    ):
                        min_ram_available_mb = mem.ram_available_mb
                    if mem.swap_used_mb is not None and (
                        max_swap_used_mb is None or mem.swap_used_mb > max_swap_used_mb
                    ):
                        max_swap_used_mb = mem.swap_used_mb

                def build_metrics(
                    *, reason: str | None = None, existing: dict[str, Any] | None = None
                ) -> dict[str, Any]:
                    snapshot_memory()
                    base_metrics = dict(existing) if isinstance(existing, dict) else {}
                    base_metrics.update(
                        {
                            "total_duration_s": round(max(0.0, loop.time() - job_started_at), 2),
                            "stage_durations_s": dict(stage_durations),
                            "tiled_vae": tiled_vae_used,
                            "min_ram_available_mb": min_ram_available_mb,
                            "max_swap_used_mb": max_swap_used_mb,
                            "swap_active": bool(
                                max_swap_used_mb is not None
                                and start_mem.swap_used_mb is not None
                                and max_swap_used_mb > start_mem.swap_used_mb + 32
                            ),
                        }
                    )
                    if reason:
                        base_metrics["reason"] = reason
                    return base_metrics

                try:
                    params = generation.params if isinstance(generation.params, dict) else {}
                    loras_raw = (
                        params.get("loras") if isinstance(params.get("loras"), list) else []
                    )
                    lora_specs = tuple(
                        LoraConfig(
                            name=str(item.get("name", "")),
                            strength_model=float(item.get("strength_model", 0.8)),
                            strength_clip=float(item.get("strength_clip", 0.8)),
                        )
                        for item in loras_raw
                        if isinstance(item, dict) and item.get("name")
                    )
                    hires_fix = bool(params.get("hires_fix", False))
                    hires_scale = float(params.get("hires_scale", 1.5))
                    hires_denoise = float(params.get("hires_denoise", 0.38))
                    hires_steps = int(params.get("hires_steps", DEFAULT_HIRES_STEPS))
                    hires_mode = str(params.get("hires_mode", "latent"))
                    hires_upscaler_raw = params.get("hires_upscaler")
                    hires_upscaler = str(hires_upscaler_raw) if hires_upscaler_raw else None
                    detail_enhance = str(params.get("detail_enhance", "off"))
                    sharpen = bool(params.get("sharpen", False))
                    web_search = bool(params.get("web_search", False))
                    style = str(params.get("style", "none"))
                    original_prompt = str(params.get("original_prompt", generation.prompt))
                    refine = bool(params.get("refine", False))
                    denoise = float(params.get("denoise", 1.0))
                    source_image_id = params.get("source_image_id")
                    clip_skip = int(params.get("clip_skip", 1))
                    vae = str(params.get("vae", "embedded"))
                    upscale_factor = int(params.get("upscale_factor", 0))
                    upscaler_raw = params.get("upscaler")
                    upscaler = str(upscaler_raw) if upscaler_raw else None
                    heavy_job = hires_fix or upscale_factor > 0 or generation.mode == "upscale"
                    limits = self.active_limits()
                    stored_plan = (
                        params.get("render_plan")
                        if isinstance(params.get("render_plan"), dict)
                        else {}
                    )
                    max_out_dim = int(
                        stored_plan.get("max_output_dimension", limits.max_output_dimension)
                    )
                    max_out_px = int(
                        stored_plan.get("max_output_pixels", limits.max_output_pixels)
                    )
                    plan = compute_render_plan(
                        generation.width,
                        generation.height,
                        hires_fix=hires_fix,
                        hires_scale=hires_scale,
                        upscale_factor=upscale_factor,
                        limits=limits,
                    )
                    out_w = int(stored_plan.get("output_width", plan.output_width))
                    out_h = int(stored_plan.get("output_height", plan.output_height))
                    per_image_steps = generation.steps + (hires_steps if hires_fix else 0)
                    total_steps = per_image_steps * generation.count

                    initial_stage = (
                        GenerationStage.RESEARCHING.value
                        if web_search and self.tempest is not None and self.tempest.configured
                        else GenerationStage.PREPARING.value
                    )
                    generation.status = GenerationStatus.RUNNING
                    generation.started_at = utcnow()
                    generation.progress = 1.0
                    generation.current_step = 0
                    generation.current_image = 0
                    generation.total_steps = total_steps
                    generation.error = None
                    _with_params(generation, stage=initial_stage)
                    await session.commit()
                    await self._publish_generation(session, generation)

                    if web_search and self.tempest is not None and self.tempest.configured:
                        record_stage_time(GenerationStage.RESEARCHING.value)
                        research_payload = {
                            "id": generation.id,
                            "status": generation.status.value,
                            "stage": GenerationStage.RESEARCHING.value,
                            "stage_label": stage_label(GenerationStage.RESEARCHING.value),
                            "progress": 1.0,
                            "current_step": 0,
                            "current_image": 0,
                            "total_steps": total_steps,
                        }
                        self.events.publish("generation.stage", research_payload)
                        try:
                            research = await self.tempest.research_prompt(
                                original_prompt, style=style
                            )
                            generation.prompt = compose_prompt(research.enriched_prompt, style)
                            _with_params(
                                generation,
                                stage=GenerationStage.PREPARING.value,
                                web_research=research.to_dict(),
                            )
                            await session.commit()
                            await self._publish_generation(session, generation)
                        except Exception as research_exc:
                            logger.warning(
                                "Busca Tempest-AI falhou para job %s (%s); "
                                "seguindo com prompt original.",
                                generation.id,
                                research_exc,
                            )
                            _with_params(
                                generation,
                                stage=GenerationStage.PREPARING.value,
                                web_research={"error": str(research_exc)},
                            )
                            await session.commit()
                        record_stage_time(GenerationStage.PREPARING.value)

                    model = self.catalog.find(generation.model)
                    if model is None:
                        raise ShadowError(
                            f"O modelo '{generation.model}' não está mais disponível."
                        )
                    if not model.supported:
                        raise ShadowError(model.reason or "Esta família de modelo não é suportada.")

                    uploaded_source_name: str | None = None
                    if generation.mode in ("img2img", "upscale"):
                        if not isinstance(source_image_id, str) or not source_image_id:
                            raise ShadowError("Imagem de origem ausente para esta operação.")
                        source_image = await session.get(Image, source_image_id)
                        if source_image is None or not self.storage.image_path(
                            source_image
                        ).is_file():
                            raise ShadowError(
                                "A imagem de origem não foi encontrada no disco."
                            )
                        source_bytes = await asyncio.to_thread(
                            self.storage.read_bytes, source_image
                        )
                        uploaded_source_name = await self.engine.upload_image(
                            source_bytes, f"shadow_src_{source_image.id[:8]}.png"
                        )

                    base_seed = (
                        generation.seed
                        if generation.seed >= 0
                        else secrets.randbelow(MAX_SEED + 1)
                    )
                    for position in range(generation.count):
                        if cancel_event.is_set():
                            raise GenerationCancelledError("Geração cancelada pelo usuário.")
                        actual_seed = (base_seed + position) % (MAX_SEED + 1)
                        host_mem = read_host_memory()
                        use_tiled = should_use_tiled_vae(
                            plan.diffusion_width,
                            plan.diffusion_height,
                            ram_available_mb=host_mem.ram_available_mb,
                            force=(model.family == "sdxl"),
                        )
                        tiled_vae_used = tiled_vae_used or use_tiled
                        spec = GenerationSpec(
                            generation_id=generation.id,
                            image_index=position,
                            mode=generation.mode,
                            prompt=generation.prompt,
                            negative_prompt=generation.negative_prompt,
                            model=model.name,
                            model_family=model.family,
                            width=generation.width,
                            height=generation.height,
                            steps=generation.steps,
                            cfg=generation.cfg,
                            seed=actual_seed,
                            sampler=generation.sampler,
                            scheduler=generation.scheduler,
                            clip_skip=clip_skip,
                            vae=vae,
                            loras=lora_specs,
                            hires_fix=hires_fix,
                            hires_scale=hires_scale,
                            hires_denoise=hires_denoise,
                            hires_steps=hires_steps,
                            hires_mode=hires_mode,
                            detail_enhance=detail_enhance,
                            upscale_factor=upscale_factor,
                            upscaler=upscaler,
                            hires_upscaler=hires_upscaler,
                            source_image_name=uploaded_source_name,
                            denoise=denoise,
                            refine=refine,
                            tiled_vae=use_tiled,
                            max_output_dimension=max_out_dim,
                            max_output_pixels=max_out_px,
                        )

                        image_state = {
                            "stage": GenerationStage.PREPARING.value,
                            "step": 0,
                        }

                        async def publish_progress_and_stage(
                            next_stage: str,
                            step_in_image: int,
                            current_position: int = position,
                            emit_stage_event: bool = False,
                        ) -> None:
                            per_image_pct = compute_stage_progress(
                                stage=next_stage,
                                step_in_image=step_in_image,
                                base_steps=generation.steps,
                                hires_fix=hires_fix,
                                hires_steps=hires_steps,
                                upscale_factor=upscale_factor,
                            )
                            overall = (
                                (current_position + (per_image_pct / 100.0)) / generation.count
                            ) * 100.0
                            # Nunca publica 100% antes de salvar a imagem final.
                            capped_progress = min(
                                99.0, max(generation.progress, round(overall, 1))
                            )
                            generation.progress = capped_progress
                            generation.current_image = current_position
                            generation.total_steps = total_steps
                            step_total = current_position * per_image_steps + min(
                                step_in_image, per_image_steps
                            )
                            generation.current_step = min(total_steps, step_total)
                            _with_params(generation, stage=next_stage)
                            await session.commit()
                            payload = {
                                "id": generation.id,
                                "status": generation.status.value,
                                "stage": next_stage,
                                "stage_label": stage_label(next_stage),
                                "progress": generation.progress,
                                "current_step": generation.current_step,
                                "current_image": generation.current_image,
                                "total_steps": generation.total_steps,
                            }
                            self.events.publish("generation.progress", payload)
                            if emit_stage_event:
                                self.events.publish("generation.stage", payload)

                        async def on_stage(
                            next_stage: str,
                            _detail: str | None = None,
                            current_position: int = position,
                            state: dict[str, Any] = image_state,
                        ) -> None:
                            if next_stage == state["stage"]:
                                return
                            record_stage_time(next_stage)
                            snapshot_memory()
                            state["stage"] = next_stage
                            await publish_progress_and_stage(
                                next_stage,
                                int(state["step"]),
                                current_position=current_position,
                                emit_stage_event=True,
                            )

                        async def on_progress(
                            step: int,
                            max_steps: int,
                            current_position: int = position,
                            state: dict[str, Any] = image_state,
                        ) -> None:
                            scaled = (
                                round((max(0, min(step, max_steps)) / max_steps) * per_image_steps)
                                if max_steps > 0
                                else 0
                            )
                            state["step"] = max(int(state["step"]), scaled)
                            current_img_stage = str(state["stage"])
                            inferred = current_img_stage
                            if current_img_stage in (
                                GenerationStage.PREPARING.value,
                                GenerationStage.BASE.value,
                                GenerationStage.HIRES.value,
                            ):
                                if hires_fix and int(state["step"]) > generation.steps:
                                    inferred = GenerationStage.HIRES.value
                                elif int(state["step"]) > 0:
                                    inferred = GenerationStage.BASE.value
                            stage_changed = inferred != current_img_stage
                            if stage_changed:
                                record_stage_time(inferred)
                                state["stage"] = inferred
                            await publish_progress_and_stage(
                                str(state["stage"]),
                                int(state["step"]),
                                current_position=current_position,
                                emit_stage_event=stage_changed,
                            )

                        result = await self.engine.generate(
                            spec,
                            on_progress=on_progress,
                            on_stage=on_stage,
                            cancel_event=cancel_event,
                        )
                        if cancel_event.is_set():
                            raise GenerationCancelledError("Geração cancelada pelo usuário.")

                        await on_stage(GenerationStage.SAVING.value, None)

                        image_id = new_uuid()
                        png_meta = {
                            "software": "ShadowGenerator",
                            "workflow_version": result.meta.get("workflow_version"),
                            "prompt": generation.prompt,
                            "original_prompt": params.get(
                                "original_prompt", generation.prompt
                            ),
                            "negative_prompt": generation.negative_prompt,
                            "original_negative_prompt": params.get(
                                "original_negative_prompt", generation.negative_prompt
                            ),
                            "model": generation.model,
                            "seed": result.seed,
                            "steps": generation.steps,
                            "cfg": generation.cfg,
                            "sampler": generation.sampler,
                            "scheduler": generation.scheduler,
                            "style": params.get("style", "none"),
                            "clip_skip": clip_skip,
                            "vae": vae,
                            "tiled_vae": bool(result.meta.get("tiled_vae", use_tiled)),
                            "hires_fix": hires_fix,
                            "hires_scale": hires_scale,
                            "hires_denoise": hires_denoise,
                            "hires_steps": hires_steps,
                            "hires_mode": result.meta.get("hires_mode", hires_mode),
                            "detail_enhance": detail_enhance,
                            "sharpen": sharpen,
                            "web_search": web_search,
                            "web_research": generation.params.get("web_research")
                            if isinstance(generation.params, dict)
                            else None,
                            "source_image_id": source_image_id,
                            "upscale_factor": upscale_factor,
                            "upscaler": upscaler,
                            "loras": loras_raw,
                            "base_width": generation.width,
                            "base_height": generation.height,
                            "diffusion_width": plan.diffusion_width,
                            "diffusion_height": plan.diffusion_height,
                            "output_width": out_w,
                            "output_height": out_h,
                            "width": out_w,
                            "height": out_h,
                        }
                        stored = await asyncio.to_thread(
                            self.storage.save, image_id, result.data, png_meta, sharpen=sharpen
                        )
                        if cancel_event.is_set():
                            await asyncio.to_thread(
                                self.storage.delete_files,
                                stored.filename,
                                stored.thumbnail_filename,
                            )
                            raise GenerationCancelledError("Geração cancelada pelo usuário.")

                        image_meta = {
                            **result.meta,
                            "vae": vae,
                            "tiled_vae": bool(result.meta.get("tiled_vae", use_tiled)),
                            "clip_skip": clip_skip,
                            "hires_fix": hires_fix,
                            "upscale_factor": upscale_factor,
                            "upscaler": upscaler,
                        }
                        image = Image(
                            id=image_id,
                            generation_id=generation.id,
                            position=position,
                            filename=stored.filename,
                            thumbnail_filename=stored.thumbnail_filename,
                            width=stored.width,
                            height=stored.height,
                            file_size=stored.file_size,
                            seed=result.seed,
                            meta=image_meta,
                        )
                        generation.images.append(image)
                        generation.current_image = position + 1
                        generation.current_step = (position + 1) * per_image_steps
                        generation.total_steps = total_steps
                        is_last_image = position + 1 == generation.count
                        generation.progress = (
                            99.0
                            if is_last_image
                            else min(99.0, round(((position + 1) / generation.count) * 100.0, 1))
                        )
                        await session.commit()
                        image_out = ImageOut.from_db(image, generation)
                        await self._publish_generation(session, generation)
                        self.events.publish(
                            "image.created", {"image": image_out.model_dump(mode="json")}
                        )

                    record_stage_time(GenerationStage.COMPLETED.value)
                    generation.status = GenerationStatus.COMPLETED
                    generation.progress = 100.0
                    generation.current_image = generation.count
                    generation.current_step = total_steps
                    generation.total_steps = total_steps
                    generation.completed_at = utcnow()
                    generation.error = None
                    _with_params(
                        generation,
                        stage=GenerationStage.COMPLETED.value,
                        metrics=build_metrics(
                            existing=generation.params.get("metrics")
                            if isinstance(generation.params, dict)
                            else None
                        ),
                    )
                    await session.commit()
                    await self._publish_generation(session, generation)
                except GenerationCancelledError:
                    record_stage_time(GenerationStage.CANCELLED.value)
                    await session.rollback()
                    fresh = await session.get(
                        Generation,
                        job_id,
                        options=[selectinload(Generation.images)],
                        populate_existing=True,
                    )
                    if fresh is not None:
                        fresh.status = GenerationStatus.CANCELLED
                        fresh.completed_at = utcnow()
                        fresh.error = None
                        # Nunca deixar 100% em job cancelado.
                        fresh.progress = 0.0 if not fresh.images else min(fresh.progress, 99.0)
                        _with_params(
                            fresh,
                            stage=GenerationStage.CANCELLED.value,
                            metrics=build_metrics(
                                reason="cancelled_by_user",
                                existing=fresh.params.get("metrics")
                                if isinstance(fresh.params, dict)
                                else None,
                            ),
                        )
                        await session.commit()
                        await self._publish_generation(session, fresh)
                except asyncio.CancelledError:
                    await self._mark_failed_after_shutdown(session, job_id)
                    raise
                except Exception as exc:
                    record_stage_time(GenerationStage.FAILED.value)
                    if isinstance(exc, EngineError) and not isinstance(
                        exc, GenerationCancelledError
                    ):
                        logger.warning("Geração %s falhou: %s", job_id, exc)
                    else:
                        logger.exception("Geração %s falhou inesperadamente", job_id)
                    await session.rollback()
                    fresh = await session.get(
                        Generation,
                        job_id,
                        options=[selectinload(Generation.images)],
                        populate_existing=True,
                    )
                    if fresh is not None:
                        friendly = self._friendly_error(exc)
                        fresh.status = GenerationStatus.FAILED
                        fresh.error = friendly
                        fresh.completed_at = utcnow()
                        if fresh.progress >= 100.0:
                            fresh.progress = 99.0 if fresh.images else 0.0
                        _with_params(
                            fresh,
                            stage=GenerationStage.FAILED.value,
                            metrics=build_metrics(
                                reason=friendly,
                                existing=fresh.params.get("metrics")
                                if isinstance(fresh.params, dict)
                                else None,
                            ),
                        )
                        await session.commit()
                        await self._publish_generation(session, fresh)
        finally:
            self._cancel_events.pop(job_id, None)
            self._current_job_id = None
            self._job_started_monotonic = None
            self._set_engine_busy(False)
            self._publish_queue()
            if (
                heavy_job
                and self.settings.free_memory_after_heavy_job
                and self.active_limits().profile == "low"
            ):
                with contextlib.suppress(Exception):
                    await self.engine.free_memory()

    async def _mark_failed_after_shutdown(self, session: AsyncSession, job_id: str) -> None:
        try:
            await session.rollback()
            fresh = await session.get(
                Generation,
                job_id,
                options=[selectinload(Generation.images)],
                populate_existing=True,
            )
            if fresh is not None and fresh.status == GenerationStatus.RUNNING:
                fresh.status = GenerationStatus.FAILED
                fresh.error = "A geração foi interrompida porque o servidor foi encerrado."
                fresh.completed_at = utcnow()
                if fresh.progress >= 100.0:
                    fresh.progress = 99.0 if fresh.images else 0.0
                _with_params(fresh, stage=GenerationStage.FAILED.value)
                await session.commit()
                await self._publish_generation(session, fresh)
        except Exception:
            logger.exception(
                "Não foi possível registrar a falha do job %s no desligamento.", job_id
            )

    async def _publish_generation(self, session: AsyncSession, generation: Generation) -> None:
        fresh = await session.get(
            Generation,
            generation.id,
            options=[selectinload(Generation.images)],
            populate_existing=True,
        )
        if fresh is None:
            return
        out = GenerationOut.from_db(fresh, queue_position=self.position_of(fresh.id))
        self.events.publish("generation.updated", {"generation": out.model_dump(mode="json")})

    def _publish_queue(self) -> None:
        self.events.publish("queue.updated", self.queue_stats().model_dump(mode="json"))

    async def _safe_interrupt(self) -> None:
        try:
            await self.engine.interrupt()
        except Exception:
            logger.debug("Falha ao interromper o motor.", exc_info=True)

    async def _remove_files(self, files: list[tuple[str, str | None]]) -> None:
        for filename, thumbnail_filename in files:
            await asyncio.to_thread(self.storage.delete_files, filename, thumbnail_filename)

    @staticmethod
    def _friendly_error(exc: Exception) -> str:
        if isinstance(exc, ShadowError):
            return str(exc)
        return "Erro interno durante a geração. Consulte os logs do backend para mais detalhes."

    async def _monitor_engine(self) -> None:
        while True:
            try:
                await self.check_engine_health()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Falha ao monitorar o ComfyUI")
            interval = (
                self.settings.engine_monitor_busy_interval_seconds
                if self._current_job_id is not None
                else self.settings.engine_monitor_interval_seconds
            )
            await asyncio.sleep(interval)
