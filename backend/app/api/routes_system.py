"""Rotas de sistema: saúde, estado do motor, recursos do host e modelos disponíveis."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.deps import get_state
from app.schemas import (
    HealthResponse,
    ModelListOut,
    ProfileLimitsOut,
    PromptResearchOut,
    PromptResearchRequest,
    ResearchSourceOut,
    StylePresetOut,
    SystemResourcesOut,
    TempestStatusOut,
)
from app.state import AppState
from app.styles import STYLE_PRESETS
from app.system_info import read_host_memory

router = APIRouter(prefix="/api", tags=["sistema"])
root_router = APIRouter(tags=["sistema"])


@root_router.get("/health", include_in_schema=False)
async def root_health_check(state: AppState = Depends(get_state)) -> dict[str, str]:
    """Alias leve para probes locais em /health sem sobrecarregar o ComfyUI."""
    return {
        "status": "ok",
        "name": state.settings.app_name,
        "version": state.settings.version,
    }


@router.get("/health", response_model=HealthResponse)
async def health_check(state: AppState = Depends(get_state)) -> HealthResponse:
    engine_status = await state.queue.check_engine_health()
    limits = state.queue.active_limits()
    mem = read_host_memory()
    return HealthResponse(
        status="ok",
        name=state.settings.app_name,
        version=state.settings.version,
        engine=engine_status,
        queue=state.queue.queue_stats(),
        system=SystemResourcesOut(
            profile=limits.profile,
            ram_total_mb=mem.ram_total_mb,
            ram_available_mb=mem.ram_available_mb,
            swap_total_mb=mem.swap_total_mb,
            swap_used_mb=mem.swap_used_mb,
            limits=ProfileLimitsOut.from_limits(limits),
        ),
        tempest=TempestStatusOut(
            configured=state.tempest.configured,
            url=state.tempest.base_url,
        ),
    )


@router.post("/prompts/research", response_model=PromptResearchOut)
async def research_prompt(
    payload: PromptResearchRequest, state: AppState = Depends(get_state)
) -> PromptResearchOut:
    """Pesquisa um assunto na web via Tempest-AI para enriquecer o prompt visual."""
    result = await state.tempest.research_prompt(
        payload.prompt,
        style=payload.style,
        language=payload.language,
    )
    return PromptResearchOut(
        original_prompt=result.original_prompt,
        enriched_prompt=result.enriched_prompt,
        summary=result.summary,
        query=result.query,
        sources=[
            ResearchSourceOut(title=s.title, url=s.url, snippet=s.snippet)
            for s in result.sources
        ],
        used_llm=result.used_llm,
        used_extract=result.used_extract,
        cached=result.cached,
    )


@router.get("/models", response_model=ModelListOut)
async def list_models(state: AppState = Depends(get_state)) -> ModelListOut:
    models, default_model = state.catalog.list_models()
    return ModelListOut(
        models=models,
        default_model=default_model,
        models_dir=str(state.catalog.models_dir),
        supported_families=sorted({model.family for model in models if model.supported}),
        vaes=state.catalog.list_vaes(),
        upscalers=state.catalog.list_upscalers(),
        loras=state.catalog.list_loras(),
        embeddings=state.catalog.list_embeddings(),
        default_vae=state.catalog.default_vae(),
        default_upscaler=state.catalog.default_upscaler(),
        styles=[
            StylePresetOut(
                id=preset.id,
                label=preset.label,
                description=preset.description,
                suffix=preset.suffix,
                negative_extra=preset.negative_extra,
            )
            for preset in STYLE_PRESETS.values()
        ],
    )
