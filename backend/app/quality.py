"""Cálculo de dimensões para hires fix e upscale, espelhado no frontend."""

from __future__ import annotations

from dataclasses import dataclass

from app.constants import (
    DIMENSION_STEP,
    MAX_DIFFUSION_DIMENSION,
    MAX_DIFFUSION_PIXELS,
    MAX_OUTPUT_DIMENSION,
    MAX_OUTPUT_PIXELS,
)


def round_to_step(value: float, step: int = DIMENSION_STEP) -> int:
    return max(step, int(value / step + 0.5) * step)


def floor_to_step(value: float, step: int = DIMENSION_STEP) -> int:
    return max(step, int(value // step) * step)


@dataclass(frozen=True)
class RenderPlan:
    base_width: int
    base_height: int
    diffusion_width: int
    diffusion_height: int
    output_width: int
    output_height: int


def clamp_output_dimensions(width: int, height: int) -> tuple[int, int]:
    """Reduz proporcionalmente para caber nos limites de saída (múltiplos de 8)."""
    max_dim = MAX_OUTPUT_DIMENSION
    max_pixels = MAX_OUTPUT_PIXELS
    scale = 1.0
    if max(width, height) > max_dim:
        scale = min(scale, max_dim / max(width, height))
    if width * height * scale * scale > max_pixels:
        scale = min(scale, (max_pixels / (width * height)) ** 0.5)
    if scale >= 1.0:
        return width, height
    scaled_width = floor_to_step(width * scale)
    scaled_height = floor_to_step(height * scale)
    # Garante que o arredondamento para baixo não deixe de respeitar os limites.
    while (
        scaled_width > max_dim
        or scaled_height > max_dim
        or scaled_width * scaled_height > max_pixels
    ):
        scaled_width = max(DIMENSION_STEP, scaled_width - DIMENSION_STEP)
        scaled_height = max(DIMENSION_STEP, scaled_height - DIMENSION_STEP)
    return scaled_width, scaled_height


def compute_render_plan(
    base_width: int,
    base_height: int,
    *,
    hires_fix: bool,
    hires_scale: float,
    upscale_factor: int,
) -> RenderPlan:
    if hires_fix:
        diffusion_width = round_to_step(base_width * hires_scale)
        diffusion_height = round_to_step(base_height * hires_scale)
    else:
        diffusion_width = base_width
        diffusion_height = base_height

    if upscale_factor > 0:
        output_width, output_height = clamp_output_dimensions(
            diffusion_width * upscale_factor,
            diffusion_height * upscale_factor,
        )
    else:
        output_width, output_height = diffusion_width, diffusion_height

    return RenderPlan(
        base_width=base_width,
        base_height=base_height,
        diffusion_width=diffusion_width,
        diffusion_height=diffusion_height,
        output_width=output_width,
        output_height=output_height,
    )


def diffusion_exceeds_limit(plan: RenderPlan) -> bool:
    return (
        plan.diffusion_width > MAX_DIFFUSION_DIMENSION
        or plan.diffusion_height > MAX_DIFFUSION_DIMENSION
        or plan.diffusion_width * plan.diffusion_height > MAX_DIFFUSION_PIXELS
    )


def format_pixels(value: int) -> str:
    return f"{value:,}".replace(",", ".")


def format_megapixels(value: int) -> str:
    text = f"{value / 1_000_000:.2f}".rstrip("0").rstrip(".")
    return text.replace(".", ",")
