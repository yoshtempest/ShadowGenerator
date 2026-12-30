"""Limites e padrões compartilhados pela API, fila e interface."""

from __future__ import annotations

MAX_PROMPT_LENGTH = 2000
MAX_NEGATIVE_PROMPT_LENGTH = 2000

MIN_DIMENSION = 256
MAX_DIMENSION = 1536
DIMENSION_STEP = 8
# SD 1.5 em 6 GB de VRAM: manter em até ~1 megapixel para evitar OOM.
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

SUPPORTED_MODEL_FAMILIES = frozenset({"sd15"})
SUPPORTED_MODES = frozenset({"txt2img"})
