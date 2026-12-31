"""Templates de workflow disponíveis (importar módulos registra-os)."""

from app.engine.workflows import image_upscale, sd15_txt2img, sdxl_txt2img  # noqa: F401
from app.engine.workflows.registry import (
    WorkflowTemplate,
    workflow_registry,
)

__all__ = ["WorkflowTemplate", "workflow_registry"]
