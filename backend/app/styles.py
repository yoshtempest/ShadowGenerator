"""Presets de estilo: sufixos em inglês e limpeza leve de termos duplicados."""

from __future__ import annotations

import re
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

# Termos vazios/redundantes que costumam ser repetidos em prompts gerados por IA.
_REDUNDANT_FILLER_TOKENS = frozenset(
    {
        "4k",
        "8k",
        "4k resolution",
        "8k resolution",
        "uhd",
        "ultra hd",
        "hdr",
        "raw photo",
    }
)


def _normalize_clause(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def clean_prompt(prompt: str) -> str:
    """Remove segmentos duplicados e buzzwords vazias repetidas sem mutilar o sentido."""
    if "," not in prompt:
        return prompt
    raw_parts = prompt.split(",")
    cleaned: list[str] = []
    seen: set[str] = set()
    filler_seen = False
    removed_duplicate = False
    for raw in raw_parts:
        part = re.sub(r"\s+", " ", raw).strip()
        if not part:
            continue
        key = part.lower()
        if key in seen:
            removed_duplicate = True
            continue
        if key in _REDUNDANT_FILLER_TOKENS:
            if filler_seen:
                removed_duplicate = True
                continue
            filler_seen = True
        seen.add(key)
        cleaned.append(part)
    if not removed_duplicate:
        return prompt
    return ", ".join(cleaned)


def compose_prompt(prompt: str, style_id: str) -> str:
    preset = STYLE_PRESETS.get(style_id or "none")
    cleaned = clean_prompt(prompt)
    if preset is None or not preset.suffix:
        return cleaned if cleaned != prompt else prompt
    lowered_prompt = _normalize_clause(cleaned)
    existing_clauses = {
        _normalize_clause(part) for part in cleaned.split(",") if part.strip()
    }
    extra: list[str] = []
    for raw_term in preset.suffix.split(","):
        term = raw_term.strip()
        if not term:
            continue
        key = _normalize_clause(term)
        if key in existing_clauses or key in lowered_prompt:
            continue
        extra.append(term)
    if not extra:
        return cleaned.rstrip(" ,")
    base = cleaned.rstrip(" ,")
    if not base:
        return ", ".join(extra)
    return f"{base}, {', '.join(extra)}"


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
