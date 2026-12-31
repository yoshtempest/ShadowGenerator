"""Registro de templates de workflow do ComfyUI.

Cada template mapeia (modo, família de modelo) para um construtor de grafo no
formato de API do ComfyUI. Novos recursos (img2img, inpaint, ControlNet, LoRA,
upscale etc.) entram como novos templates/modos sem alterar a fila ou a API.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from app.engine.base import GenerationSpec

WorkflowBuilder = Callable[[GenerationSpec], dict[str, Any]]


@dataclass(frozen=True)
class WorkflowTemplate:
    name: str
    mode: str
    families: frozenset[str]
    builder: WorkflowBuilder


class WorkflowRegistry:
    def __init__(self) -> None:
        self._templates: list[WorkflowTemplate] = []

    def register(self, template: WorkflowTemplate) -> None:
        self._templates = [t for t in self._templates if t.name != template.name]
        self._templates.append(template)

    def resolve(self, mode: str, family: str) -> WorkflowTemplate | None:
        for template in self._templates:
            if template.mode == mode and family in template.families:
                return template
        return None

    def supported_families(self, mode: str) -> frozenset[str]:
        families: set[str] = set()
        for template in self._templates:
            if template.mode == mode:
                families.update(template.families)
        return frozenset(families)

    def list_templates(self) -> list[WorkflowTemplate]:
        return list(self._templates)


workflow_registry = WorkflowRegistry()
