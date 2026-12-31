"""Workflow dedicado de upscale sob demanda (Aprimorar HD 2x) com refino opcional."""

from __future__ import annotations

from typing import Any

from app.constants import EMBEDDED_VAE
from app.domain import ModelFamily
from app.engine.base import GenerationSpec
from app.engine.workflows.registry import WorkflowTemplate, workflow_registry
from app.engine.workflows.sd15_txt2img import (
    NODE_CHECKPOINT,
    NODE_DECODE,
    NODE_HIRES_ENCODE,
    NODE_HIRES_SAMPLER,
    NODE_LOAD_IMAGE,
    NODE_NEGATIVE,
    NODE_POSITIVE,
    NODE_SAVE,
    NODE_UPSCALE_IMAGE,
    NODE_UPSCALE_MODEL,
    NODE_UPSCALE_SCALE,
    NODE_VAE,
    build_decode_node,
    build_encode_tiled_node,
)
from app.exceptions import AssetNotInstalledError, InvalidParameterError
from app.quality import clamp_output_dimensions

UPSCALE_WORKFLOW_VERSION = "image_upscale@1"


def build_image_upscale(spec: GenerationSpec) -> dict[str, Any]:
    """Amplia uma imagem já existente (2x/4x) e opcionalmente aplica refino leve."""
    if not spec.source_image_name:
        raise InvalidParameterError("Upscale sob demanda requer uma imagem de origem.")
    if not spec.upscaler:
        raise AssetNotInstalledError(
            "Nenhum modelo de upscale selecionado ou instalado em models/upscale_models."
        )

    factor = max(2, spec.upscale_factor or 2)
    output_width, output_height = clamp_output_dimensions(
        spec.width * factor,
        spec.height * factor,
        max_dim=spec.max_output_dimension,
        max_pixels=spec.max_output_pixels,
    )
    filename_prefix = f"shadow_hd_{spec.generation_id[:8]}_{spec.image_index:02d}"

    graph: dict[str, Any] = {
        NODE_LOAD_IMAGE: {
            "class_type": "LoadImage",
            "inputs": {"image": spec.source_image_name},
            "_meta": {"title": "Carregar imagem original"},
        },
        NODE_UPSCALE_MODEL: {
            "class_type": "UpscaleModelLoader",
            "inputs": {"model_name": spec.upscaler},
            "_meta": {"title": f"Carregar upscaler {spec.upscaler}"},
        },
        NODE_UPSCALE_IMAGE: {
            "class_type": "ImageUpscaleWithModel",
            "inputs": {
                "upscale_model": [NODE_UPSCALE_MODEL, 0],
                "image": [NODE_LOAD_IMAGE, 0],
            },
            "_meta": {"title": "Ampliar com modelo neural"},
        },
        NODE_UPSCALE_SCALE: {
            "class_type": "ImageScale",
            "inputs": {
                "image": [NODE_UPSCALE_IMAGE, 0],
                "upscale_method": "lanczos",
                "width": output_width,
                "height": output_height,
                "crop": "disabled",
            },
            "_meta": {"title": "Ajustar resolução HD"},
        },
    }

    final_image: list[Any] = [NODE_UPSCALE_SCALE, 0]

    if spec.refine:
        graph[NODE_CHECKPOINT] = {
            "class_type": "CheckpointLoaderSimple",
            "inputs": {"ckpt_name": spec.model},
            "_meta": {"title": "Carregar checkpoint para refino"},
        }
        vae_source: list[Any] = [NODE_CHECKPOINT, 2]
        if spec.vae and spec.vae != EMBEDDED_VAE:
            graph[NODE_VAE] = {
                "class_type": "VAELoader",
                "inputs": {"vae_name": spec.vae},
                "_meta": {"title": "Carregar VAE"},
            }
            vae_source = [NODE_VAE, 0]

        clip_source: list[Any] = [NODE_CHECKPOINT, 1]
        if spec.model_family == ModelFamily.SDXL.value:
            graph[NODE_POSITIVE] = {
                "class_type": "CLIPTextEncodeSDXL",
                "inputs": {
                    "clip": clip_source,
                    "width": output_width,
                    "height": output_height,
                    "crop_w": 0,
                    "crop_h": 0,
                    "target_width": output_width,
                    "target_height": output_height,
                    "text_g": spec.prompt,
                    "text_l": spec.prompt,
                },
                "_meta": {"title": "Prompt positivo SDXL"},
            }
            graph[NODE_NEGATIVE] = {
                "class_type": "CLIPTextEncodeSDXL",
                "inputs": {
                    "clip": clip_source,
                    "width": output_width,
                    "height": output_height,
                    "crop_w": 0,
                    "crop_h": 0,
                    "target_width": output_width,
                    "target_height": output_height,
                    "text_g": spec.negative_prompt,
                    "text_l": spec.negative_prompt,
                },
                "_meta": {"title": "Prompt negativo SDXL"},
            }
        else:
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

        graph[NODE_HIRES_ENCODE] = build_encode_tiled_node(
            [NODE_UPSCALE_SCALE, 0],
            vae_source,
            tile_size=spec.vae_tile_size,
            overlap=spec.vae_tile_overlap,
            title="Codificar imagem HD (tiled)",
        )
        graph[NODE_HIRES_SAMPLER] = {
            "class_type": "KSampler",
            "inputs": {
                "model": [NODE_CHECKPOINT, 0],
                "positive": [NODE_POSITIVE, 0],
                "negative": [NODE_NEGATIVE, 0],
                "latent_image": [NODE_HIRES_ENCODE, 0],
                "seed": spec.seed,
                "steps": spec.steps,
                "cfg": spec.cfg,
                "sampler_name": spec.sampler,
                "scheduler": spec.scheduler,
                "denoise": spec.denoise,
            },
            "_meta": {"title": "Refino leve de micro-detalhes"},
        }
        graph[NODE_DECODE] = build_decode_node(
            [NODE_HIRES_SAMPLER, 0],
            vae_source,
            use_tiled=True,
            tile_size=spec.vae_tile_size,
            overlap=spec.vae_tile_overlap,
            title="Decodificar imagem HD",
        )
        final_image = [NODE_DECODE, 0]

    graph[NODE_SAVE] = {
        "class_type": "SaveImage",
        "inputs": {"images": final_image, "filename_prefix": filename_prefix},
        "_meta": {"title": "Salvar imagem HD"},
    }
    return graph


workflow_registry.register(
    WorkflowTemplate(
        name="image_upscale",
        mode="upscale",
        families=frozenset({ModelFamily.SD15.value, ModelFamily.SDXL.value}),
        builder=build_image_upscale,
    )
)
