"""Workflow txt2img e img2img para checkpoints SDXL / SDXL Lightning.

Usa CLIPTextEncodeSDXL e VAEDecodeTiled obrigatório para caber com segurança em
6 GB de VRAM / 8 GB de RAM (ex.: 1024x1024 em 4-8 passos com SDXL Lightning).
"""

from __future__ import annotations

from typing import Any

from app.constants import EMBEDDED_VAE
from app.domain import ModelFamily
from app.engine.base import GenerationSpec
from app.engine.workflows.registry import WorkflowTemplate, workflow_registry
from app.engine.workflows.sd15_txt2img import (
    NODE_CHECKPOINT,
    NODE_CLIP_SKIP,
    NODE_DECODE,
    NODE_IMG2IMG_ENCODE,
    NODE_IMG2IMG_SCALE,
    NODE_LATENT,
    NODE_LOAD_IMAGE,
    NODE_NEGATIVE,
    NODE_POSITIVE,
    NODE_SAMPLER,
    NODE_SAVE,
    NODE_UPSCALE_IMAGE,
    NODE_UPSCALE_MODEL,
    NODE_UPSCALE_SCALE,
    NODE_VAE,
    apply_detail_enhance,
    build_decode_node,
    build_encode_tiled_node,
    lora_node_id,
)
from app.exceptions import AssetNotInstalledError, InvalidParameterError
from app.quality import clamp_output_dimensions

SDXL_WORKFLOW_VERSION = "sdxl_txt2img@1"


def build_txt2img_sdxl(spec: GenerationSpec) -> dict[str, Any]:
    """Monta o grafo SDXL (txt2img ou img2img) com VAEDecodeTiled sempre ativo."""
    filename_prefix = f"shadow_{spec.generation_id[:8]}_{spec.image_index:02d}"
    graph: dict[str, Any] = {
        NODE_CHECKPOINT: {
            "class_type": "CheckpointLoaderSimple",
            "inputs": {"ckpt_name": spec.model},
            "_meta": {"title": "Carregar checkpoint SDXL"},
        },
    }

    vae_source: list[Any] = [NODE_CHECKPOINT, 2]
    if spec.vae and spec.vae != EMBEDDED_VAE:
        graph[NODE_VAE] = {
            "class_type": "VAELoader",
            "inputs": {"vae_name": spec.vae},
            "_meta": {"title": "Carregar VAE SDXL"},
        }
        vae_source = [NODE_VAE, 0]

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

    model_source = apply_detail_enhance(graph, model_source, spec.detail_enhance, is_sdxl=True)

    # SDXL usa CLIPTextEncodeSDXL (encoders G e L + dimensões alvo).
    graph[NODE_POSITIVE] = {
        "class_type": "CLIPTextEncodeSDXL",
        "inputs": {
            "clip": clip_source,
            "width": spec.width,
            "height": spec.height,
            "crop_w": 0,
            "crop_h": 0,
            "target_width": spec.width,
            "target_height": spec.height,
            "text_g": spec.prompt,
            "text_l": spec.prompt,
        },
        "_meta": {"title": "Prompt positivo SDXL"},
    }
    graph[NODE_NEGATIVE] = {
        "class_type": "CLIPTextEncodeSDXL",
        "inputs": {
            "clip": clip_source,
            "width": spec.width,
            "height": spec.height,
            "crop_w": 0,
            "crop_h": 0,
            "target_width": spec.width,
            "target_height": spec.height,
            "text_g": spec.negative_prompt,
            "text_l": spec.negative_prompt,
        },
        "_meta": {"title": "Prompt negativo SDXL"},
    }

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
            title="Codificar imagem base SDXL",
        )
        latent_source: list[Any] = [NODE_IMG2IMG_ENCODE, 0]
        denoise = spec.denoise
    else:
        graph[NODE_LATENT] = {
            "class_type": "EmptyLatentImage",
            "inputs": {
                "width": spec.width,
                "height": spec.height,
                "batch_size": 1,
            },
            "_meta": {"title": "Latente vazio SDXL"},
        }
        latent_source = [NODE_LATENT, 0]
        denoise = 1.0

    graph[NODE_SAMPLER] = {
        "class_type": "KSampler",
        "inputs": {
            "model": model_source,
            "positive": [NODE_POSITIVE, 0],
            "negative": [NODE_NEGATIVE, 0],
            "latent_image": latent_source,
            "seed": spec.seed,
            "steps": spec.steps,
            "cfg": spec.cfg,
            "sampler_name": spec.sampler,
            "scheduler": spec.scheduler,
            "denoise": denoise,
        },
        "_meta": {"title": "Amostragem SDXL"},
    }

    # Em SDXL, VAEDecodeTiled é sempre obrigatório para evitar OOM em 6 GB VRAM / 8 GB RAM.
    graph[NODE_DECODE] = build_decode_node(
        [NODE_SAMPLER, 0],
        vae_source,
        use_tiled=True,
        tile_size=spec.vae_tile_size,
        overlap=spec.vae_tile_overlap,
        title="Decodificar VAE SDXL",
    )
    final_image: list[Any] = [NODE_DECODE, 0]

    if spec.upscale_factor > 0:
        if not spec.upscaler:
            raise AssetNotInstalledError(
                "Upscale solicitado, mas nenhum modelo de upscale foi selecionado."
            )
        output_width, output_height = clamp_output_dimensions(
            spec.width * spec.upscale_factor,
            spec.height * spec.upscale_factor,
            max_dim=spec.max_output_dimension,
            max_pixels=spec.max_output_pixels,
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
        "_meta": {"title": "Salvar imagem SDXL"},
    }
    return graph


workflow_registry.register(
    WorkflowTemplate(
        name="sdxl_txt2img",
        mode="txt2img",
        families=frozenset({ModelFamily.SDXL.value}),
        builder=build_txt2img_sdxl,
    )
)
workflow_registry.register(
    WorkflowTemplate(
        name="sdxl_img2img",
        mode="img2img",
        families=frozenset({ModelFamily.SDXL.value}),
        builder=build_txt2img_sdxl,
    )
)
