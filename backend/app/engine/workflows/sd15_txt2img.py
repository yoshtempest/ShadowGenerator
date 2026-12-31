"""Workflow txt2img e img2img para checkpoints Stable Diffusion 1.5.

Inclui VAE dedicado opcional, VAE em tiles (VAEDecodeTiled / VAEEncodeTiled),
realce nativo de detalhes (FreeU_V2, RescaleCFG, PerturbedAttentionGuidance),
CLIP skip, cadeia de LoRAs, Hires fix em espaço de pixels (com fallback latente)
e upscale opcional com modelo. Os nós 1-7 mantêm IDs estáveis (saída em "7").
"""

from __future__ import annotations

from typing import Any

from app.constants import EMBEDDED_VAE
from app.domain import ModelFamily
from app.engine.base import GenerationSpec
from app.engine.workflows.registry import WorkflowTemplate, workflow_registry
from app.exceptions import AssetNotInstalledError, InvalidParameterError
from app.quality import clamp_output_dimensions, compute_render_plan, should_use_tiled_vae

WORKFLOW_VERSION = "sd15_txt2img@4"
IMG2IMG_WORKFLOW_VERSION = "sd15_img2img@1"

# IDs estáveis dos nós base.
NODE_CHECKPOINT = "1"
NODE_POSITIVE = "2"
NODE_NEGATIVE = "3"
NODE_LATENT = "4"
NODE_SAMPLER = "5"
NODE_DECODE = "6"
NODE_SAVE = "7"

# IDs dos nós extras.
NODE_VAE = "8"
NODE_CLIP_SKIP = "9"
NODE_LORA_START = 10  # 10, 11, 12 (até 3 LoRAs)
NODE_HIRES_UPSCALE = "13"
NODE_HIRES_SAMPLER = "14"
NODE_UPSCALE_MODEL = "15"
NODE_UPSCALE_IMAGE = "16"
NODE_UPSCALE_SCALE = "17"

# IDs de realce de detalhes, pixel-space Hires e img2img.
NODE_FREEU = "18"
NODE_PAG = "19"
NODE_RESCALE_CFG = "20"
NODE_HIRES_BASE_DECODE = "21"
NODE_HIRES_UPSCALE_MODEL = "22"
NODE_HIRES_UPSCALE_IMAGE = "23"
NODE_HIRES_UPSCALE_SCALE = "24"
NODE_HIRES_ENCODE = "25"
NODE_LOAD_IMAGE = "26"
NODE_IMG2IMG_SCALE = "27"
NODE_IMG2IMG_ENCODE = "28"


def lora_node_id(index: int) -> str:
    return str(NODE_LORA_START + index)


def apply_detail_enhance(
    graph: dict[str, Any],
    model_source: list[Any],
    mode: str,
    *,
    is_sdxl: bool = False,
) -> list[Any]:
    """Aplica nós nativos do ComfyUI v0.50.0 para melhorar nitidez/micro-contraste."""
    normalized = (mode or "off").strip().lower()
    if normalized not in ("subtle", "strong"):
        return model_source

    if is_sdxl:
        b1, b2 = (1.1, 1.2) if normalized == "subtle" else (1.18, 1.28)
    else:
        b1, b2 = (1.15, 1.25) if normalized == "subtle" else (1.25, 1.35)

    graph[NODE_FREEU] = {
        "class_type": "FreeU_V2",
        "inputs": {
            "model": model_source,
            "b1": b1,
            "b2": b2,
            "s1": 0.9,
            "s2": 0.2,
        },
        "_meta": {"title": "Realce FreeU V2"},
    }
    model_source = [NODE_FREEU, 0]

    if normalized == "strong":
        graph[NODE_PAG] = {
            "class_type": "PerturbedAttentionGuidance",
            "inputs": {
                "model": model_source,
                "scale": 2.0,
            },
            "_meta": {"title": "Perturbed Attention Guidance (PAG)"},
        }
        model_source = [NODE_PAG, 0]

    graph[NODE_RESCALE_CFG] = {
        "class_type": "RescaleCFG",
        "inputs": {
            "model": model_source,
            "multiplier": 0.7,
        },
        "_meta": {"title": "Rescale CFG"},
    }
    return [NODE_RESCALE_CFG, 0]


def build_decode_node(
    samples_source: list[Any],
    vae_source: list[Any],
    *,
    use_tiled: bool,
    tile_size: int = 512,
    overlap: int = 64,
    title: str = "Decodificar VAE",
) -> dict[str, Any]:
    if use_tiled:
        return {
            "class_type": "VAEDecodeTiled",
            "inputs": {
                "samples": samples_source,
                "vae": vae_source,
                "tile_size": tile_size,
                "overlap": overlap,
                "temporal_size": 64,
                "temporal_overlap": 8,
            },
            "_meta": {"title": f"{title} (tiled)"},
        }
    return {
        "class_type": "VAEDecode",
        "inputs": {"samples": samples_source, "vae": vae_source},
        "_meta": {"title": title},
    }


def build_encode_tiled_node(
    pixels_source: list[Any],
    vae_source: list[Any],
    *,
    tile_size: int = 512,
    overlap: int = 64,
    title: str = "Codificar VAE (tiled)",
) -> dict[str, Any]:
    return {
        "class_type": "VAEEncodeTiled",
        "inputs": {
            "pixels": pixels_source,
            "vae": vae_source,
            "tile_size": tile_size,
            "overlap": overlap,
            "temporal_size": 64,
            "temporal_overlap": 8,
        },
        "_meta": {"title": title},
    }


def build_txt2img_sd15(spec: GenerationSpec) -> dict[str, Any]:
    """Monta o grafo (formato de API do ComfyUI) para txt2img ou img2img em SD 1.5."""
    filename_prefix = f"shadow_{spec.generation_id[:8]}_{spec.image_index:02d}"
    graph: dict[str, Any] = {
        NODE_CHECKPOINT: {
            "class_type": "CheckpointLoaderSimple",
            "inputs": {"ckpt_name": spec.model},
            "_meta": {"title": "Carregar checkpoint"},
        },
    }

    # ------------------------------------------------------------ plano de renderização
    plan = compute_render_plan(
        spec.width,
        spec.height,
        hires_fix=spec.hires_fix,
        hires_scale=spec.hires_scale,
        upscale_factor=spec.upscale_factor,
    )
    output_width, output_height = plan.output_width, plan.output_height
    if spec.upscale_factor > 0:
        output_width, output_height = clamp_output_dimensions(
            plan.diffusion_width * spec.upscale_factor,
            plan.diffusion_height * spec.upscale_factor,
            max_dim=spec.max_output_dimension,
            max_pixels=spec.max_output_pixels,
        )

    # ------------------------------------------------------------ VAE
    vae_source: list[Any] = [NODE_CHECKPOINT, 2]
    if spec.vae and spec.vae != EMBEDDED_VAE:
        graph[NODE_VAE] = {
            "class_type": "VAELoader",
            "inputs": {"vae_name": spec.vae},
            "_meta": {"title": "Carregar VAE"},
        }
        vae_source = [NODE_VAE, 0]

    # ------------------------------------------------------------ CLIP skip
    clip_source: list[Any] = [NODE_CHECKPOINT, 1]
    if spec.clip_skip and spec.clip_skip > 1:
        graph[NODE_CLIP_SKIP] = {
            "class_type": "CLIPSetLastLayer",
            "inputs": {
                "clip": [NODE_CHECKPOINT, 1],
                "stop_at_clip_layer": -abs(int(spec.clip_skip)),
            },
            "_meta": {"title": f"CLIP skip {spec.clip_skip}"},
        }
        clip_source = [NODE_CLIP_SKIP, 0]

    # ------------------------------------------------------------ LoRAs
    model_source: list[Any] = [NODE_CHECKPOINT, 0]
    for index, lora in enumerate(spec.loras):
        node_id = lora_node_id(index)
        graph[node_id] = {
            "class_type": "LoraLoader",
            "inputs": {
                "model": model_source,
                "clip": clip_source,
                "lora_name": lora.name,
                "strength_model": lora.strength_model,
                "strength_clip": lora.strength_clip,
            },
            "_meta": {"title": f"LoRA {lora.name}"},
        }
        model_source = [node_id, 0]
        clip_source = [node_id, 1]

    # ------------------------------------------------------------ realce nativo de detalhes
    model_source = apply_detail_enhance(graph, model_source, spec.detail_enhance, is_sdxl=False)

    # ------------------------------------------------------------ prompts
    graph[NODE_POSITIVE] = {
        "class_type": "CLIPTextEncode",
        "inputs": {"text": spec.prompt, "clip": clip_source},
        "_meta": {"title": "Prompt positivo"},
    }
    graph[NODE_NEGATIVE] = {
        "class_type": "CLIPTextEncode",
        "inputs": {"text": spec.negative_prompt, "clip": clip_source},
        "_meta": {"title": "Prompt negativo"},
    }

    # ------------------------------------------------------------ entrada latente (txt2img/img2img)
    if spec.mode == "img2img":
        if not spec.source_image_name:
            raise InvalidParameterError("img2img requer uma imagem de origem.")
        graph[NODE_LOAD_IMAGE] = {
            "class_type": "LoadImage",
            "inputs": {"image": spec.source_image_name},
            "_meta": {"title": "Carregar imagem base"},
        }
        graph[NODE_IMG2IMG_SCALE] = {
            "class_type": "ImageScale",
            "inputs": {
                "image": [NODE_LOAD_IMAGE, 0],
                "upscale_method": "lanczos",
                "width": spec.width,
                "height": spec.height,
                "crop": "disabled",
            },
            "_meta": {"title": "Ajustar imagem base"},
        }
        graph[NODE_IMG2IMG_ENCODE] = build_encode_tiled_node(
            [NODE_IMG2IMG_SCALE, 0],
            vae_source,
            tile_size=spec.vae_tile_size,
            overlap=spec.vae_tile_overlap,
            title="Codificar imagem base",
        )
        base_latent_source: list[Any] = [NODE_IMG2IMG_ENCODE, 0]
        base_denoise = spec.denoise
    else:
        graph[NODE_LATENT] = {
            "class_type": "EmptyLatentImage",
            "inputs": {
                "width": spec.width,
                "height": spec.height,
                "batch_size": 1,
            },
            "_meta": {"title": "Latente vazio"},
        }
        base_latent_source = [NODE_LATENT, 0]
        base_denoise = 1.0

    # ------------------------------------------------------------ primeira passada
    graph[NODE_SAMPLER] = {
        "class_type": "KSampler",
        "inputs": {
            "model": model_source,
            "positive": [NODE_POSITIVE, 0],
            "negative": [NODE_NEGATIVE, 0],
            "latent_image": base_latent_source,
            "seed": spec.seed,
            "steps": spec.steps,
            "cfg": spec.cfg,
            "sampler_name": spec.sampler,
            "scheduler": spec.scheduler,
            "denoise": base_denoise,
        },
        "_meta": {"title": "Amostragem base"},
    }
    final_latent: list[Any] = [NODE_SAMPLER, 0]

    # ------------------------------------------------------------ Hires fix (pixel ou latente)
    hires_upscaler = spec.hires_upscaler or spec.upscaler
    use_pixel_hires = bool(
        spec.hires_fix
        and hires_upscaler
        and (spec.hires_mode == "pixel" or spec.hires_mode == "auto")
    )
    if spec.hires_fix:
        if use_pixel_hires and hires_upscaler:
            base_tiled = should_use_tiled_vae(spec.width, spec.height, force=spec.tiled_vae)
            graph[NODE_HIRES_BASE_DECODE] = build_decode_node(
                [NODE_SAMPLER, 0],
                vae_source,
                use_tiled=base_tiled,
                tile_size=spec.vae_tile_size,
                overlap=spec.vae_tile_overlap,
                title="Decodificar base (Hires pixel)",
            )
            graph[NODE_HIRES_UPSCALE_MODEL] = {
                "class_type": "UpscaleModelLoader",
                "inputs": {"model_name": hires_upscaler},
                "_meta": {"title": f"Upscaler Hires {hires_upscaler}"},
            }
            graph[NODE_HIRES_UPSCALE_IMAGE] = {
                "class_type": "ImageUpscaleWithModel",
                "inputs": {
                    "upscale_model": [NODE_HIRES_UPSCALE_MODEL, 0],
                    "image": [NODE_HIRES_BASE_DECODE, 0],
                },
                "_meta": {"title": "Ampliar base (pixel-space)"},
            }
            graph[NODE_HIRES_UPSCALE_SCALE] = {
                "class_type": "ImageScale",
                "inputs": {
                    "image": [NODE_HIRES_UPSCALE_IMAGE, 0],
                    "upscale_method": "lanczos",
                    "width": plan.diffusion_width,
                    "height": plan.diffusion_height,
                    "crop": "disabled",
                },
                "_meta": {"title": "Ajustar resolução de refino"},
            }
            graph[NODE_HIRES_ENCODE] = build_encode_tiled_node(
                [NODE_HIRES_UPSCALE_SCALE, 0],
                vae_source,
                tile_size=spec.vae_tile_size,
                overlap=spec.vae_tile_overlap,
                title="Codificar para refino Hires",
            )
            hires_latent_source: list[Any] = [NODE_HIRES_ENCODE, 0]
        else:
            graph[NODE_HIRES_UPSCALE] = {
                "class_type": "LatentUpscale",
                "inputs": {
                    "samples": [NODE_SAMPLER, 0],
                    "upscale_method": "bislerp",
                    "width": plan.diffusion_width,
                    "height": plan.diffusion_height,
                    "crop": "disabled",
                },
                "_meta": {"title": "Ampliar latente (Hires fix)"},
            }
            hires_latent_source = [NODE_HIRES_UPSCALE, 0]

        graph[NODE_HIRES_SAMPLER] = {
            "class_type": "KSampler",
            "inputs": {
                "model": model_source,
                "positive": [NODE_POSITIVE, 0],
                "negative": [NODE_NEGATIVE, 0],
                "latent_image": hires_latent_source,
                "seed": spec.seed,
                "steps": spec.hires_steps,
                "cfg": spec.cfg,
                "sampler_name": spec.sampler,
                "scheduler": spec.scheduler,
                "denoise": spec.hires_denoise,
            },
            "_meta": {"title": "Refino Hires fix"},
        }
        final_latent = [NODE_HIRES_SAMPLER, 0]

    # ------------------------------------------------------------ decodificação final
    use_tiled = should_use_tiled_vae(
        plan.diffusion_width, plan.diffusion_height, force=spec.tiled_vae
    )
    graph[NODE_DECODE] = build_decode_node(
        final_latent,
        vae_source,
        use_tiled=use_tiled,
        tile_size=spec.vae_tile_size,
        overlap=spec.vae_tile_overlap,
    )
    final_image: list[Any] = [NODE_DECODE, 0]

    # ------------------------------------------------------------ upscale final com modelo
    if spec.upscale_factor > 0:
        if not spec.upscaler:
            raise AssetNotInstalledError(
                "Upscale solicitado, mas nenhum modelo de upscale foi selecionado."
            )
        graph[NODE_UPSCALE_MODEL] = {
            "class_type": "UpscaleModelLoader",
            "inputs": {"model_name": spec.upscaler},
            "_meta": {"title": f"Carregar upscaler {spec.upscaler}"},
        }
        graph[NODE_UPSCALE_IMAGE] = {
            "class_type": "ImageUpscaleWithModel",
            "inputs": {
                "upscale_model": [NODE_UPSCALE_MODEL, 0],
                "image": [NODE_DECODE, 0],
            },
            "_meta": {"title": "Upscale com modelo"},
        }
        graph[NODE_UPSCALE_SCALE] = {
            "class_type": "ImageScale",
            "inputs": {
                "image": [NODE_UPSCALE_IMAGE, 0],
                "upscale_method": "lanczos",
                "width": output_width,
                "height": output_height,
                "crop": "disabled",
            },
            "_meta": {"title": "Ajustar resolução final"},
        }
        final_image = [NODE_UPSCALE_SCALE, 0]

    graph[NODE_SAVE] = {
        "class_type": "SaveImage",
        "inputs": {"images": final_image, "filename_prefix": filename_prefix},
        "_meta": {"title": "Salvar imagem"},
    }
    return graph


workflow_registry.register(
    WorkflowTemplate(
        name="sd15_txt2img",
        mode="txt2img",
        families=frozenset({ModelFamily.SD15.value}),
        builder=build_txt2img_sd15,
    )
)
workflow_registry.register(
    WorkflowTemplate(
        name="sd15_img2img",
        mode="img2img",
        families=frozenset({ModelFamily.SD15.value}),
        builder=build_txt2img_sd15,
    )
)
