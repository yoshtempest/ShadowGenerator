"""Fila de gerações com um worker único (uma GPU) e publicação de eventos."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import secrets
from collections import deque

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import Settings
from app.constants import MAX_SEED
from app.database import Database
from app.db_models import Generation, Image, new_uuid, utcnow
from app.domain import ACTIVE_STATUSES, GenerationStatus
from app.engine.base import Engine, EngineHealth, GenerationSpec, LoraConfig
from app.exceptions import (
    ConflictError,
    EngineError,
    GenerationCancelledError,
    NotFoundError,
    ShadowError,
)
from app.quality import compute_render_plan
from app.schemas import (
    EngineStatusOut,
    GenerationOut,
    GenerationRequest,
    ImageOut,
    ModelInfoOut,
    QueueStatsOut,
)
from app.services.events import EventBus
from app.services.models import ModelCatalog
from app.services.storage import ImageStorage
from app.styles import compose_negative_prompt, compose_prompt

logger = logging.getLogger(__name__)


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
    ) -> None:
        self.settings = settings
        self.db = db
        self.engine = engine
        self.storage = storage
        self.events = events
        self.catalog = catalog

        self._pending: deque[str] = deque()
        self._wake = asyncio.Event()
        self._worker_task: asyncio.Task[None] | None = None
        self._monitor_task: asyncio.Task[None] | None = None
        self._cancel_events: dict[str, asyncio.Event] = {}
        self._current_job_id: str | None = None
        self._stopping = False
        self._engine_status: EngineStatusOut | None = None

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
                        select(Generation).where(Generation.status == GenerationStatus.RUNNING)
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

    def position_of(self, job_id: str) -> int | None:
        try:
            return self._pending.index(job_id) + 1
        except ValueError:
            return None

    async def check_engine_health(self) -> EngineStatusOut:
        health: EngineHealth = await self.engine.health()
        status = EngineStatusOut(
            online=health.online,
            url=health.url,
            version=health.version,
            device_name=health.device_name,
            vram_total_mb=health.vram_total_mb,
            vram_free_mb=health.vram_free_mb,
            error=health.error,
            checked_at=health.checked_at,
        )
        previous = self._engine_status
        self._engine_status = status
        if (
            previous is None
            or previous.online != status.online
            or previous.version != status.version
            or previous.device_name != status.device_name
            or previous.vram_total_mb != status.vram_total_mb
        ):
            self.events.publish("engine.status", {"engine": status.model_dump(mode="json")})
        return status

    # ------------------------------------------------------------------ comandos
    async def enqueue(self, request: GenerationRequest, model: ModelInfoOut) -> GenerationOut:
        style = request.style
        final_prompt = compose_prompt(request.prompt, style)
        final_negative = compose_negative_prompt(request.negative_prompt, style)
        vae = self.catalog.resolve_vae(request.vae)
        upscaler = (
            self.catalog.resolve_upscaler(request.upscaler)
            if request.upscale_factor > 0
            else None
        )
        self.catalog.validate_loras([lora.name for lora in request.loras])
        loras = [lora.model_dump() for lora in request.loras]
        plan = compute_render_plan(
            request.width,
            request.height,
            hires_fix=request.hires_fix,
            hires_scale=request.hires_scale,
            upscale_factor=request.upscale_factor,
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
            "upscale_factor": request.upscale_factor,
            "upscaler": upscaler,
            "loras": loras,
            "render_plan": {
                "base_width": plan.base_width,
                "base_height": plan.base_height,
                "diffusion_width": plan.diffusion_width,
                "diffusion_height": plan.diffusion_height,
                "output_width": plan.output_width,
                "output_height": plan.output_height,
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
                generation.completed_at = utcnow()
                generation.error = None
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
                raise
            except Exception:
                logger.exception("Erro inesperado no worker ao processar %s", job_id)
                self._current_job_id = None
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
        try:
            async with self.db.session() as session:
                generation = await session.get(
                    Generation, job_id, options=[selectinload(Generation.images)]
                )
                if generation is None or generation.status != GenerationStatus.QUEUED:
                    return
                try:
                    params = generation.params if isinstance(generation.params, dict) else {}
                    loras_raw = params.get("loras") if isinstance(params.get("loras"), list) else []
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
                    hires_denoise = float(params.get("hires_denoise", 0.45))
                    hires_steps = int(params.get("hires_steps", 15))
                    clip_skip = int(params.get("clip_skip", 1))
                    vae = str(params.get("vae", "embedded"))
                    upscale_factor = int(params.get("upscale_factor", 0))
                    upscaler_raw = params.get("upscaler")
                    upscaler = str(upscaler_raw) if upscaler_raw else None
                    plan = compute_render_plan(
                        generation.width,
                        generation.height,
                        hires_fix=hires_fix,
                        hires_scale=hires_scale,
                        upscale_factor=upscale_factor,
                    )
                    per_image_steps = generation.steps + (hires_steps if hires_fix else 0)
                    total_steps = per_image_steps * generation.count

                    generation.status = GenerationStatus.RUNNING
                    generation.started_at = utcnow()
                    generation.progress = 0.0
                    generation.current_step = 0
                    generation.current_image = 0
                    generation.total_steps = total_steps
                    generation.error = None
                    await session.commit()
                    await self._publish_generation(session, generation)

                    model = self.catalog.find(generation.model)
                    if model is None:
                        raise ShadowError(
                            f"O modelo '{generation.model}' não está mais disponível."
                        )
                    if not model.supported:
                        raise ShadowError(model.reason or "Esta família de modelo não é suportada.")

                    base_seed = (
                        generation.seed if generation.seed >= 0 else secrets.randbelow(MAX_SEED + 1)
                    )
                    for position in range(generation.count):
                        if cancel_event.is_set():
                            raise GenerationCancelledError("Geração cancelada pelo usuário.")
                        actual_seed = (base_seed + position) % (MAX_SEED + 1)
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
                            upscale_factor=upscale_factor,
                            upscaler=upscaler,
                        )

                        async def on_progress(
                            step: int, max_steps: int, current_position: int = position
                        ) -> None:
                            fraction = (
                                max(0.0, min(1.0, step / max_steps)) if max_steps > 0 else 0.0
                            )
                            generation.progress = round(
                                ((current_position + fraction) / generation.count) * 100.0, 1
                            )
                            generation.current_image = current_position
                            generation.total_steps = total_steps
                            generation.current_step = min(
                                total_steps,
                                round((current_position + fraction) * per_image_steps),
                            )
                            await session.commit()
                            self.events.publish(
                                "generation.progress",
                                {
                                    "id": generation.id,
                                    "status": generation.status.value,
                                    "progress": generation.progress,
                                    "current_step": generation.current_step,
                                    "current_image": generation.current_image,
                                    "total_steps": generation.total_steps,
                                },
                            )

                        result = await self.engine.generate(
                            spec, on_progress=on_progress, cancel_event=cancel_event
                        )
                        if cancel_event.is_set():
                            raise GenerationCancelledError("Geração cancelada pelo usuário.")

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
                            "hires_fix": hires_fix,
                            "hires_scale": hires_scale,
                            "hires_denoise": hires_denoise,
                            "hires_steps": hires_steps,
                            "upscale_factor": upscale_factor,
                            "upscaler": upscaler,
                            "loras": loras_raw,
                            "base_width": generation.width,
                            "base_height": generation.height,
                            "diffusion_width": plan.diffusion_width,
                            "diffusion_height": plan.diffusion_height,
                            "output_width": plan.output_width,
                            "output_height": plan.output_height,
                            "width": plan.output_width,
                            "height": plan.output_height,
                        }
                        stored = await asyncio.to_thread(
                            self.storage.save, image_id, result.data, png_meta
                        )
                        image_meta = {
                            **result.meta,
                            "vae": vae,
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
                        generation.progress = round(((position + 1) / generation.count) * 100.0, 1)
                        await session.commit()
                        image_out = ImageOut.from_db(image, generation)
                        await self._publish_generation(session, generation)
                        self.events.publish(
                            "image.created", {"image": image_out.model_dump(mode="json")}
                        )

                    generation.status = GenerationStatus.COMPLETED
                    generation.progress = 100.0
                    generation.current_image = generation.count
                    generation.current_step = total_steps
                    generation.total_steps = total_steps
                    generation.completed_at = utcnow()
                    generation.error = None
                    await session.commit()
                    await self._publish_generation(session, generation)
                except GenerationCancelledError:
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
                        await session.commit()
                        await self._publish_generation(session, fresh)
                except asyncio.CancelledError:
                    await self._mark_failed_after_shutdown(session, job_id)
                    raise
                except Exception as exc:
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
                        fresh.status = GenerationStatus.FAILED
                        fresh.error = self._friendly_error(exc)
                        fresh.completed_at = utcnow()
                        await session.commit()
                        await self._publish_generation(session, fresh)
        finally:
            self._cancel_events.pop(job_id, None)
            self._current_job_id = None
            self._publish_queue()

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
            await asyncio.sleep(self.settings.engine_monitor_interval_seconds)
