"""Rotas de sistema: saúde, estado do motor e modelos disponíveis."""

from __future__ import annotations

from fastapi import APIRouter, Depends

from app.api.deps import get_state
from app.schemas import HealthResponse, ModelListOut, StylePresetOut
from app.state import AppState
from app.styles import STYLE_PRESETS

router = APIRouter(prefix="/api", tags=["sistema"])


@router.get("/health", response_model=HealthResponse)
async def health_check(state: AppState = Depends(get_state)) -> HealthResponse:
    engine_status = await state.queue.check_engine_health()
    return HealthResponse(
        status="ok",
        name=state.settings.app_name,
        version=state.settings.version,
        engine=engine_status,
        queue=state.queue.queue_stats(),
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
