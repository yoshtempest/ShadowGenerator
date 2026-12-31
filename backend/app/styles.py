"""Presets de estilo: sufixos em inglês aplicados ao prompt e ao negativo."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class StylePreset:
    id: str
    label: str
    description: str
    suffix: str
    negative_extra: str = ""


STYLE_PRESETS: dict[str, StylePreset] = {
    "none": StylePreset(
        id="none",
        label="Automático",
        description="Usa apenas o prompt escrito por você.",
        suffix="",
    ),
    "realistic": StylePreset(
        id="realistic",
        label="Fotografia realista",
        description="Pele natural, lente 85mm, luz suave e foco nítido.",
        suffix=(
            "photorealistic, natural skin texture, realistic lighting, 85mm lens, "
            "shallow depth of field, sharp focus, detailed eyes"
        ),
        negative_extra="cartoon, illustration, 3d render, cgi, painting, plastic skin",
    ),
    "fantasy": StylePreset(
        id="fantasy",
        label="Fantasia épica",
        description="Concept art épica, iluminação dramática e névoa volumétrica.",
        suffix=(
            "epic fantasy concept art, dramatic cinematic lighting, volumetric fog, "
            "intricate details, highly detailed, matte painting, sharp focus"
        ),
        negative_extra="photo, low detail, blurry, flat lighting",
    ),
    "digital_art": StylePreset(
        id="digital_art",
        label="Ilustração digital",
        description="Pinceladas detalhadas, cores vivas e acabamento de concept art.",
        suffix=(
            "digital painting, detailed brushwork, vibrant colors, atmospheric lighting, "
            "concept art, intricate details, sharp focus"
        ),
        negative_extra="sketch, rough, low detail, blurry, watermark",
    ),
    "cinematic": StylePreset(
        id="cinematic",
        label="Cinematográfico",
        description="Still de cinema, lente anamórfica e cores tratadas.",
        suffix=(
            "cinematic still, dramatic lighting, anamorphic lens, film grain, "
            "shallow depth of field, color graded, highly detailed, sharp focus"
        ),
        negative_extra="cartoon, flat lighting, low detail, blurry",
    ),
    "anime": StylePreset(
        id="anime",
        label="Anime",
        description="Visual de key art de anime, line art limpo e cores vibrantes.",
        suffix=(
            "anime key visual, clean line art, vibrant colors, detailed shading, "
            "expressive eyes, studio quality, sharp focus"
        ),
        negative_extra="photorealistic, 3d render, low detail, blurry, extra fingers",
    ),
    "editorial": StylePreset(
        id="editorial",
        label="Retrato editorial",
        description="Retrato de revista com luz natural e textura de pele detalhada.",
        suffix=(
            "editorial portrait, natural skin texture, soft directional lighting, "
            "85mm lens, shallow depth of field, detailed eyes, sharp focus, natural colors"
        ),
        negative_extra="cartoon, illustration, overexposed, plastic skin, blurry",
    ),
}


def compose_prompt(prompt: str, style_id: str) -> str:
    preset = STYLE_PRESETS.get(style_id or "none")
    if preset is None or not preset.suffix:
        return prompt
    return f"{prompt.rstrip(' ,')}, {preset.suffix}"


def compose_negative_prompt(negative_prompt: str, style_id: str) -> str:
    preset = STYLE_PRESETS.get(style_id or "none")
    if preset is None or not preset.negative_extra:
        return negative_prompt
    existing = {part.strip().lower() for part in negative_prompt.split(",") if part.strip()}
    extra = [
        part.strip()
        for part in preset.negative_extra.split(",")
        if part.strip() and part.strip().lower() not in existing
    ]
    if not extra:
        return negative_prompt
    base = negative_prompt.strip().rstrip(",")
    if not base:
        return ", ".join(extra)
    return f"{base}, {', '.join(extra)}"
