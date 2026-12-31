"""Workflow txt2img para checkpoints Stable Diffusion 1.5.

Inclui VAE dedicado opcional, VAE decodificado em tiles (VAEDecodeTiled) para
evitar picos de RAM/VRAM, CLIP skip, cadeia de LoRAs, Hires fix (segunda
passada latente) e upscale opcional com modelo. Os nós 1-7 mantêm IDs estáveis
(o ComfyEngine localiza a imagem no nó de saída "7"); recursos extras usam IDs 8+.
"""

from __future__ import annotations

from typing import Any

from app.constants import EMBEDDED_VAE
from app.domain import ModelFamily
from app.engine.base import GenerationSpec
from app.engine.workflows.registry import WorkflowTemplate, workflow_registry
from app.exceptions import AssetNotInstalledError
from app.quality import clamp_output_dimensions, compute_render_plan, should_use_tiled_vae

WORKFLOW_VERSION = "sd15_txt2img@3"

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


def lora_node_id(index: int) -> str:
    return str(NODE_LORA_START + index)


def build_txt2img_sd15(spec: GenerationSpec) -> dict[str, Any]:
    """Monta o grafo (formato de API do ComfyUI) para uma imagem SD 1.5."""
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

    # ------------------------------------------------------------ primeira passada
    graph[NODE_LATENT] = {
        "class_type": "EmptyLatentImage",
        "inputs": {
            "width": spec.width,
            "height": spec.height,
            "batch_size": 1,
        },
        "_meta": {"title": "Latente vazio"},
    }
    graph[NODE_SAMPLER] = {
        "class_type": "KSampler",
        "inputs": {
            "model": model_source,
            "positive": [NODE_POSITIVE, 0],
            "negative": [NODE_NEGATIVE, 0],
            "latent_image": [NODE_LATENT, 0],
            "seed": spec.seed,
            "steps": spec.steps,
            "cfg": spec.cfg,
            "sampler_name": spec.sampler,
            "scheduler": spec.scheduler,
            "denoise": 1.0,
        },
        "_meta": {"title": "Amostragem base"},
    }
    final_latent: list[Any] = [NODE_SAMPLER, 0]

    # ------------------------------------------------------------ Hires fix
    if spec.hires_fix:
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
        graph[NODE_HIRES_SAMPLER] = {
            "class_type": "KSampler",
            "inputs": {
                "model": model_source,
                "positive": [NODE_POSITIVE, 0],
                "negative": [NODE_NEGATIVE, 0],
                "latent_image": [NODE_HIRES_UPSCALE, 0],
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

    # ------------------------------------------------------------ decodificação
    use_tiled = should_use_tiled_vae(
        plan.diffusion_width, plan.diffusion_height, force=spec.tiled_vae
    )
    if use_tiled:
        graph[NODE_DECODE] = {
            "class_type": "VAEDecodeTiled",
            "inputs": {
                "samples": final_latent,
                "vae": vae_source,
                "tile_size": spec.vae_tile_size,
                "overlap": spec.vae_tile_overlap,
                "temporal_size": 64,
                "temporal_overlap": 8,
            },
            "_meta": {"title": "Decodificar VAE (tiled)"},
        }
    else:
        graph[NODE_DECODE] = {
            "class_type": "VAEDecode",
            "inputs": {"samples": final_latent, "vae": vae_source},
            "_meta": {"title": "Decodificar VAE"},
        }
    final_image: list[Any] = [NODE_DECODE, 0]

    # ------------------------------------------------------------ upscale com modelo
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
