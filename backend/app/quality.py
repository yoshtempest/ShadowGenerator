"""Cálculo de dimensões, perfis de memória e estimativa de custo (espelhado no frontend)."""

from __future__ import annotations

from dataclasses import dataclass

from app.constants import (
    DIMENSION_STEP,
    LOW_PROFILE_MAX_COUNT_HIRES,
    LOW_PROFILE_MAX_COUNT_UPSCALE,
    LOW_PROFILE_MAX_DIFFUSION_PIXELS,
    LOW_PROFILE_MAX_HIRES_SCALE_LARGE_BASE,
    LOW_PROFILE_MAX_HIRES_STEPS,
    LOW_PROFILE_MAX_OUTPUT_DIMENSION,
    LOW_PROFILE_MAX_OUTPUT_PIXELS,
    LOW_PROFILE_MAX_STEPS,
    LOW_PROFILE_MAX_TOTAL_STEPS,
    MAX_CFG,
    MAX_DIFFUSION_DIMENSION,
    MAX_DIFFUSION_PIXELS,
    MAX_IMAGES_PER_JOB,
    MAX_OUTPUT_DIMENSION,
    MAX_OUTPUT_PIXELS,
    MAX_STEPS,
    MAX_TOTAL_STEPS,
    VAE_TILED_PIXEL_THRESHOLD,
    VAE_TILED_RAM_THRESHOLD_MB,
    WARN_CFG,
    WARN_TOTAL_STEPS,
)
from app.system_info import MemoryProfileName


def round_to_step(value: float, step: int = DIMENSION_STEP) -> int:
    return max(step, int(value / step + 0.5) * step)


def floor_to_step(value: float, step: int = DIMENSION_STEP) -> int:
    return max(step, int(value // step) * step)


@dataclass(frozen=True)
class ProfileLimits:
    profile: MemoryProfileName
    max_steps: int
    max_hires_steps: int
    max_total_steps: int
    max_cfg: float
    warn_cfg: float
    warn_total_steps: int
    max_diffusion_dimension: int
    max_diffusion_pixels: int
    max_output_dimension: int
    max_output_pixels: int
    max_hires_scale_large_base: float
    allow_hires_above_1_5_with_upscale: bool
    max_count_hires: int
    max_count_upscale: int


LOW_MEMORY_LIMITS = ProfileLimits(
    profile="low",
    max_steps=LOW_PROFILE_MAX_STEPS,
    max_hires_steps=LOW_PROFILE_MAX_HIRES_STEPS,
    max_total_steps=LOW_PROFILE_MAX_TOTAL_STEPS,
    max_cfg=MAX_CFG,
    warn_cfg=WARN_CFG,
    warn_total_steps=WARN_TOTAL_STEPS,
    max_diffusion_dimension=MAX_DIFFUSION_DIMENSION,
    max_diffusion_pixels=LOW_PROFILE_MAX_DIFFUSION_PIXELS,
    max_output_dimension=LOW_PROFILE_MAX_OUTPUT_DIMENSION,
    max_output_pixels=LOW_PROFILE_MAX_OUTPUT_PIXELS,
    max_hires_scale_large_base=LOW_PROFILE_MAX_HIRES_SCALE_LARGE_BASE,
    allow_hires_above_1_5_with_upscale=False,
    max_count_hires=LOW_PROFILE_MAX_COUNT_HIRES,
    max_count_upscale=LOW_PROFILE_MAX_COUNT_UPSCALE,
)

BALANCED_LIMITS = ProfileLimits(
    profile="balanced",
    max_steps=MAX_STEPS,
    max_hires_steps=MAX_STEPS,
    max_total_steps=MAX_TOTAL_STEPS,
    max_cfg=MAX_CFG,
    warn_cfg=WARN_CFG,
    warn_total_steps=WARN_TOTAL_STEPS,
    max_diffusion_dimension=MAX_DIFFUSION_DIMENSION,
    max_diffusion_pixels=MAX_DIFFUSION_PIXELS,
    max_output_dimension=MAX_OUTPUT_DIMENSION,
    max_output_pixels=MAX_OUTPUT_PIXELS,
    max_hires_scale_large_base=2.0,
    allow_hires_above_1_5_with_upscale=True,
    max_count_hires=MAX_IMAGES_PER_JOB,
    max_count_upscale=MAX_IMAGES_PER_JOB,
)


def limits_for_profile(profile: MemoryProfileName) -> ProfileLimits:
    return LOW_MEMORY_LIMITS if profile == "low" else BALANCED_LIMITS


@dataclass(frozen=True)
class RenderPlan:
    base_width: int
    base_height: int
    diffusion_width: int
    diffusion_height: int
    output_width: int
    output_height: int


@dataclass(frozen=True)
class GenerationCostEstimate:
    estimated_seconds: int
    estimated_vram_gb: float
    estimated_ram_gb: float
    risk: str  # "fast" | "moderate" | "heavy"


def clamp_output_dimensions(
    width: int,
    height: int,
    *,
    max_dim: int = MAX_OUTPUT_DIMENSION,
    max_pixels: int = MAX_OUTPUT_PIXELS,
) -> tuple[int, int]:
    """Reduz proporcionalmente para caber nos limites de saída (múltiplos de 8)."""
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
    limits: ProfileLimits | None = None,
) -> RenderPlan:
    active_limits = limits or BALANCED_LIMITS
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
            max_dim=active_limits.max_output_dimension,
            max_pixels=active_limits.max_output_pixels,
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


def diffusion_exceeds_limit(
    plan: RenderPlan, *, limits: ProfileLimits | None = None
) -> bool:
    active_limits = limits or BALANCED_LIMITS
    return (
        plan.diffusion_width > active_limits.max_diffusion_dimension
        or plan.diffusion_height > active_limits.max_diffusion_dimension
        or plan.diffusion_width * plan.diffusion_height > active_limits.max_diffusion_pixels
    )


def should_use_tiled_vae(
    diffusion_width: int,
    diffusion_height: int,
    *,
    ram_available_mb: int | None = None,
    force: bool = False,
) -> bool:
    """Usa VAEDecodeTiled acima de ~0,8 MP ou quando a RAM livre está abaixo de 2 GB."""
    if force:
        return True
    if diffusion_width * diffusion_height > VAE_TILED_PIXEL_THRESHOLD:
        return True
    return bool(
        ram_available_mb is not None and ram_available_mb < VAE_TILED_RAM_THRESHOLD_MB
    )


def estimate_generation_cost(
    *,
    width: int,
    height: int,
    steps: int,
    count: int,
    sampler: str,
    hires_fix: bool,
    hires_scale: float,
    hires_steps: int,
    upscale_factor: int,
    limits: ProfileLimits | None = None,
) -> GenerationCostEstimate:
    """Estima tempo, pico de VRAM e RAM para referência na GTX 1660 SUPER (6 GB)."""
    plan = compute_render_plan(
        width,
        height,
        hires_fix=hires_fix,
        hires_scale=hires_scale,
        upscale_factor=upscale_factor,
        limits=limits,
    )
    base_ratio = (plan.base_width * plan.base_height) / (512 * 512)
    diff_ratio = (plan.diffusion_width * plan.diffusion_height) / (512 * 512)
    sampler_factor = 1.15 if ("sde" in sampler or sampler == "heun") else 1.0

    # Base: ~0,75 s/passo em 512x512 (com atenção crescendo ~linear/suave até 768).
    base_seconds = steps * (0.75 * (base_ratio ** 1.15)) * sampler_factor
    # Hires: atenção cresce mais rápido em resoluções maiores.
    hires_seconds = (
        hires_steps * (0.85 * (diff_ratio ** 1.35)) * sampler_factor if hires_fix else 0.0
    )
    vae_seconds = 2.0 + 1.5 * diff_ratio
    upscale_seconds = (18.0 * (diff_ratio ** 1.15)) if upscale_factor > 0 else 0.0
    per_image = base_seconds + hires_seconds + vae_seconds + upscale_seconds + 2.0
    total_seconds = max(5, round(per_image * max(1, count)))

    vram_gb = min(
        5.9,
        round(
            3.6
            + 0.45 * min(diff_ratio, 4.0)
            + (0.35 if hires_fix else 0.0)
            + (0.3 if upscale_factor > 0 else 0.0),
            1,
        ),
    )
    ram_gb = round(
        2.4
        + 0.25 * min(diff_ratio, 4.0)
        + (0.45 if upscale_factor > 0 else 0.0),
        1,
    )
    if total_seconds <= 60:
        risk = "fast"
    elif total_seconds <= 120:
        risk = "moderate"
    else:
        risk = "heavy"
    return GenerationCostEstimate(
        estimated_seconds=total_seconds,
        estimated_vram_gb=vram_gb,
        estimated_ram_gb=ram_gb,
        risk=risk,
    )


def validate_profile_constraints(
    *,
    width: int,
    height: int,
    steps: int,
    cfg: float,
    count: int,
    hires_fix: bool,
    hires_scale: float,
    hires_steps: int,
    upscale_factor: int,
    limits: ProfileLimits,
    model_family: str = "sd15",
) -> str | None:
    """Valida limites combinados para o perfil de memória ativo; retorna erro ou None."""
    if model_family == "sdxl" and limits.profile == "low":
        if hires_fix:
            return (
                "No perfil 6 GB VRAM / 8 GB RAM, modelos SDXL já geram em alta resolução nativa "
                "(ex.: 1024 × 1024). Desative o Hires fix e use 'Aprimorar HD' após gerar."
            )
        if upscale_factor > 0:
            return (
                "No perfil 6 GB VRAM / 8 GB RAM, não combine SDXL com upscale na mesma geração. "
                "Gere primeiro e clique em 'Aprimorar HD (2×)' depois."
            )
        if count > 1:
            return "Com SDXL no perfil 6 GB VRAM / 8 GB RAM, gere 1 imagem por vez."

    if steps > limits.max_steps:
        return (
            f"No perfil de memória {limits.profile} (6 GB VRAM / 8 GB RAM), "
            f"os passos base devem ser no máximo {limits.max_steps} (recomendado: 20)."
        )
    if cfg > limits.max_cfg:
        return (
            f"O CFG deve ser no máximo {limits.max_cfg:g} "
            "(valores acima degradam a imagem sem aumentar detalhe)."
        )
    total_steps = steps + (hires_steps if hires_fix else 0)
    if hires_fix and hires_steps > limits.max_hires_steps:
        return (
            f"No perfil de memória {limits.profile}, os passos do Hires fix devem ser "
            f"no máximo {limits.max_hires_steps} (recomendado: 12)."
        )
    if total_steps > limits.max_total_steps:
        return (
            f"O total combinado de passos ({total_steps}) excede o limite de "
            f"{limits.max_total_steps} passos para este perfil. Reduza os passos base ou do Hires."
        )
    base_pixels = width * height
    if (
        hires_fix
        and base_pixels >= 512 * 768
        and hires_scale > limits.max_hires_scale_large_base
    ):
        return (
            f"Com resolução base de {width} × {height} px no perfil 6 GB, use Hires fix de "
            f"no máximo {limits.max_hires_scale_large_base:g}× (2× é permitido apenas em bases "
            "até 512 × 512 px)."
        )
    if (
        hires_fix
        and upscale_factor > 0
        and hires_scale > 1.5
        and not limits.allow_hires_above_1_5_with_upscale
    ):
        return (
            "Não combine Hires acima de 1,5× com upscale no perfil 6 GB / 8 GB RAM: "
            "use Hires 1,5× ou desative o upscale."
        )
    plan = compute_render_plan(
        width,
        height,
        hires_fix=hires_fix,
        hires_scale=hires_scale,
        upscale_factor=upscale_factor,
        limits=limits,
    )
    if diffusion_exceeds_limit(plan, limits=limits):
        max_mp = format_megapixels(limits.max_diffusion_pixels)
        return (
            "Com Hires fix esta resolução passaria dos limites de difusão "
            f"({plan.diffusion_width} × {plan.diffusion_height} px; máximo de "
            f"{limits.max_diffusion_dimension} px por lado e {max_mp} megapixel). "
            "Reduza a resolução base, o fator de hires ou use 'Rápida'."
        )
    if upscale_factor > 0 and count > limits.max_count_upscale:
        return (
            f"Com upscale ativo no perfil 6 GB, gere no máximo {limits.max_count_upscale} "
            "imagem por vez para evitar esgotamento de memória."
        )
    if hires_fix and count > limits.max_count_hires:
        return (
            f"Com Hires fix ativo no perfil 6 GB, gere no máximo {limits.max_count_hires} "
            "imagens por vez para evitar travamentos."
        )
    return None


def format_pixels(value: int) -> str:
    return f"{value:,}".replace(",", ".")


def format_megapixels(value: int) -> str:
    text = f"{value / 1_000_000:.2f}".rstrip("0").rstrip(".")
    return text.replace(".", ",")
