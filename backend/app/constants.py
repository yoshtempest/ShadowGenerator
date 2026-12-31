"""Limites e padrões compartilhados pela API, fila e interface."""

from __future__ import annotations

MAX_PROMPT_LENGTH = 2000
MAX_NEGATIVE_PROMPT_LENGTH = 2000

MIN_DIMENSION = 256
MAX_DIMENSION = 1536
DIMENSION_STEP = 8
# SD 1.5 em 6 GB de VRAM: manter a geração base em até ~1 megapixel para evitar OOM.
MAX_PIXELS = 1024 * 1024

MAX_IMAGES_PER_JOB = 4

MIN_SEED = 0
MAX_SEED = 4294967295  # 2**32 - 1 (limite do KSampler)
RANDOM_SEED = -1

MIN_STEPS = 1
MAX_STEPS = 60
DEFAULT_STEPS = 25

MIN_CFG = 1.0
MAX_CFG = 20.0
DEFAULT_CFG = 7.0

DEFAULT_WIDTH = 512
DEFAULT_HEIGHT = 512
DEFAULT_COUNT = 1

DEFAULT_SAMPLER = "dpmpp_2m"
DEFAULT_SCHEDULER = "karras"

# Amostradores e agendadores expostos na interface/API (todos existem no ComfyUI v0.50.0).
SUPPORTED_SAMPLERS = (
    "dpmpp_2m",
    "dpmpp_2m_sde",
    "dpmpp_3m_sde",
    "euler",
    "euler_ancestral",
    "heun",
)
SUPPORTED_SCHEDULERS = (
    "karras",
    "normal",
    "exponential",
    "sgm_uniform",
    "simple",
)

MIN_CLIP_SKIP = 1
MAX_CLIP_SKIP = 4
DEFAULT_CLIP_SKIP = 1

# Hires fix (segunda passada latente) e upscale opcional.
MIN_HIRES_SCALE = 1.2
MAX_HIRES_SCALE = 2.0
DEFAULT_HIRES_SCALE = 1.5
MIN_HIRES_DENOISE = 0.2
MAX_HIRES_DENOISE = 0.8
DEFAULT_HIRES_DENOISE = 0.45
DEFAULT_HIRES_STEPS = 15
DEFAULT_HIRES_FIX = False

# Limite da resolução intermediária/final de difusão (após o hires fix).
# Resoluções acima disso ficam lentas demais e podem causar OOM em 6 GB.
MAX_DIFFUSION_DIMENSION = 1536
MAX_DIFFUSION_PIXELS = 1_800_000

# Fatores de upscale suportados (0 = desligado). O modelo 4x é reduzido/ajustado
# para o tamanho final calculado respeitando os limites de saída.
UPSCALE_FACTORS = (0, 2, 4)
DEFAULT_UPSCALE_FACTOR = 0
MAX_OUTPUT_DIMENSION = 2048
MAX_OUTPUT_PIXELS = 2048 * 2048

MAX_LORAS_PER_JOB = 3
MAX_LORA_STRENGTH = 1.5
DEFAULT_LORA_STRENGTH = 0.8

# Sentinela para usar o VAE embutido no checkpoint em vez do VAE dedicado.
EMBEDDED_VAE = "embedded"
AUTO_VAE = "auto"

SUPPORTED_MODEL_FAMILIES = frozenset({"sd15"})
SUPPORTED_MODES = frozenset({"txt2img"})
