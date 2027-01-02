"""Limites e padrões compartilhados pela API, fila e interface."""

from __future__ import annotations

MAX_PROMPT_LENGTH = 2000
MAX_NEGATIVE_PROMPT_LENGTH = 2000
MAX_CHAT_MESSAGE_LENGTH = 2000
MAX_CHAT_TITLE_LENGTH = 120
MAX_CHAT_STATE_PROMPTS = 20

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
LOW_PROFILE_MAX_STEPS = 35
DEFAULT_STEPS = 20

MIN_CFG = 1.0
MAX_CFG = 12.0
WARN_CFG = 9.0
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
LOW_PROFILE_MAX_HIRES_SCALE_LARGE_BASE = 1.5
MIN_HIRES_DENOISE = 0.2
MAX_HIRES_DENOISE = 0.8
DEFAULT_HIRES_DENOISE = 0.38
DEFAULT_HIRES_STEPS = 12
LOW_PROFILE_MAX_HIRES_STEPS = 15
DEFAULT_HIRES_FIX = False
SUPPORTED_HIRES_MODES = ("auto", "pixel", "latent")
DEFAULT_HIRES_MODE = "auto"

# Realce de detalhes nativo do ComfyUI (FreeU_V2, RescaleCFG e PAG).
SUPPORTED_DETAIL_ENHANCE = ("off", "subtle", "strong")
DEFAULT_DETAIL_ENHANCE = "off"

# img2img / refino de imagem existente.
MIN_IMG2IMG_DENOISE = 0.15
MAX_IMG2IMG_DENOISE = 0.9
DEFAULT_IMG2IMG_DENOISE = 0.38

# Upscale sob demanda (sem difusão pesada em paralelo, seguro até 2048 px no perfil low).
STANDALONE_UPSCALE_MAX_DIMENSION_LOW = 2048
STANDALONE_UPSCALE_MAX_PIXELS_LOW = 2048 * 1536  # ~3,15 MP (ex.: 1536x2048 ou 1760x1760)

# Orçamento combinado de passos (base + hires).
MAX_TOTAL_STEPS = 60
LOW_PROFILE_MAX_TOTAL_STEPS = 50
WARN_TOTAL_STEPS = 45

# Limites de difusão (após o hires fix) e saída final (após upscale).
MAX_DIFFUSION_DIMENSION = 1536
MAX_DIFFUSION_PIXELS = 1_500_000
LOW_PROFILE_MAX_DIFFUSION_PIXELS = 1_400_000

# Fatores de upscale suportados (0 = desligado). O modelo 4x é reduzido/ajustado
# para o tamanho final calculado respeitando os limites de saída.
UPSCALE_FACTORS = (0, 2, 4)
DEFAULT_UPSCALE_FACTOR = 0
MAX_OUTPUT_DIMENSION = 2048
MAX_OUTPUT_PIXELS = 2048 * 2048
LOW_PROFILE_MAX_OUTPUT_DIMENSION = 1536
LOW_PROFILE_MAX_OUTPUT_PIXELS = 1536 * 1536  # ~2,36 MP (permite 1536x1536 e 1024x1536)

# Limites de lote em perfil conservador para evitar longas filas pesadas.
LOW_PROFILE_MAX_COUNT_HIRES = 2
LOW_PROFILE_MAX_COUNT_UPSCALE = 1

# VAE tiled: ativa automaticamente acima de ~0,8 MP ou quando RAM disponível < 2 GB.
VAE_TILED_PIXEL_THRESHOLD = 800_000
VAE_TILED_RAM_THRESHOLD_MB = 2048
VAE_TILE_SIZE = 512
VAE_TILE_OVERLAP = 64

MAX_LORAS_PER_JOB = 3
MAX_LORA_STRENGTH = 1.5
DEFAULT_LORA_STRENGTH = 0.8

# Sentinela para usar o VAE embutido no checkpoint em vez do VAE dedicado.
EMBEDDED_VAE = "embedded"
AUTO_VAE = "auto"

SUPPORTED_MODEL_FAMILIES = frozenset({"sd15", "sdxl"})
SUPPORTED_MODES = frozenset({"txt2img", "img2img", "upscale"})
