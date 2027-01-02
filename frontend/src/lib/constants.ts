import type { GenerationStatus, ProfileLimits } from '../types';

/** Limites espelhados de `backend/app/constants.py` (perfil 6 GB VRAM / 8 GB RAM). */
export const LIMITS = {
  maxPromptLength: 2000,
  maxNegativePromptLength: 2000,
  maxChatMessageLength: 2000,
  maxChatTitleLength: 120,
  minDimension: 256,
  maxDimension: 1536,
  dimensionStep: 8,
  maxPixels: 1024 * 1024,
  maxDiffusionDimension: 1536,
  maxDiffusionPixels: 1_400_000,
  maxOutputDimension: 1536,
  maxOutputPixels: 1536 * 1536,
  maxImagesPerJob: 4,
  maxCountHires: 2,
  maxCountUpscale: 1,
  minSeed: 0,
  maxSeed: 4294967295,
  minSteps: 1,
  maxSteps: 35,
  maxStepsAbsolute: 60,
  defaultSteps: 20,
  minCfg: 1,
  maxCfg: 12,
  warnCfg: 9,
  defaultCfg: 7,
  defaultWidth: 512,
  defaultHeight: 512,
  defaultCount: 1,
  defaultSampler: 'dpmpp_2m',
  defaultScheduler: 'karras',
  minClipSkip: 1,
  maxClipSkip: 4,
  defaultClipSkip: 1,
  minHiresScale: 1.2,
  maxHiresScale: 2,
  maxHiresScaleLargeBase: 1.5,
  defaultHiresScale: 1.5,
  minHiresDenoise: 0.2,
  maxHiresDenoise: 0.8,
  defaultHiresDenoise: 0.38,
  defaultHiresSteps: 12,
  maxHiresSteps: 15,
  minImg2ImgDenoise: 0.15,
  maxImg2ImgDenoise: 0.9,
  defaultImg2ImgDenoise: 0.38,
  maxTotalSteps: 50,
  warnTotalSteps: 45,
  upscaleFactors: [0, 2, 4] as const,
  maxLoras: 3,
  maxLoraStrength: 1.5,
  defaultLoraStrength: 0.8,
  clipTokenHint: 75,
  heavyEstimateConfirmSeconds: 150,
} as const;

export const DEFAULT_PROFILE_LIMITS: ProfileLimits = {
  profile: 'low',
  max_steps: LIMITS.maxSteps,
  max_hires_steps: LIMITS.maxHiresSteps,
  max_total_steps: LIMITS.maxTotalSteps,
  max_cfg: LIMITS.maxCfg,
  warn_cfg: LIMITS.warnCfg,
  warn_total_steps: LIMITS.warnTotalSteps,
  max_diffusion_dimension: LIMITS.maxDiffusionDimension,
  max_diffusion_pixels: LIMITS.maxDiffusionPixels,
  max_output_dimension: LIMITS.maxOutputDimension,
  max_output_pixels: LIMITS.maxOutputPixels,
  max_hires_scale_large_base: LIMITS.maxHiresScaleLargeBase,
  allow_hires_above_1_5_with_upscale: false,
  max_count_hires: LIMITS.maxCountHires,
  max_count_upscale: LIMITS.maxCountUpscale,
};

export const RANDOM_SEED = -1;
export const DEFAULT_VAE_AUTO = 'auto';
export const EMBEDDED_VAE = 'embedded';

export interface ResolutionPreset {
  id: string;
  label: string;
  width: number;
  height: number;
  hint: string;
}

export const RESOLUTION_PRESETS: readonly ResolutionPreset[] = [
  { id: 'square-512', label: 'Quadrado', width: 512, height: 512, hint: 'Mais rápido (~45 s com Hires)' },
  { id: 'portrait-512', label: 'Retrato', width: 512, height: 768, hint: '3:4 nativo' },
  { id: 'landscape-512', label: 'Paisagem', width: 768, height: 512, hint: '4:3 nativo' },
  { id: 'square-768', label: 'Quadrado HD', width: 768, height: 768, hint: 'Mais detalhe' },
  { id: 'portrait-768', label: 'Retrato HD', width: 768, height: 1024, hint: '3:4 (use Rápida)' },
  { id: 'landscape-768', label: 'Paisagem HD', width: 1024, height: 768, hint: '4:3 (use Rápida)' },
  { id: 'square-1024', label: 'Quadrado máx.', width: 1024, height: 1024, hint: 'Sem Hires' },
];

export const CUSTOM_RESOLUTION_ID = 'custom';

export interface PromptExample {
  label: string;
  description: string;
  prompt: string;
}

export const PROMPT_EXAMPLES: readonly PromptExample[] = [
  {
    label: 'Guerreiro dourado',
    description: 'Fantasia épica com iluminação cinematográfica',
    prompt:
      'medieval warrior wearing ornate golden armor, holding a flaming sword, dark atmospheric background, dramatic cinematic lighting, volumetric fog, highly detailed, sharp focus, fantasy concept art, epic composition',
  },
  {
    label: 'Cidade neon',
    description: 'Futurista, chuva e luzes de neon',
    prompt:
      'futuristic city at night in the rain, neon signs reflecting on wet asphalt, cinematic lighting, atmospheric haze, wide-angle street photography, highly detailed, sharp focus, 35mm film',
  },
  {
    label: 'Floresta mágica',
    description: 'Pintura digital de fantasia ao amanhecer',
    prompt:
      'enchanted forest at dawn, bioluminescent mushrooms, god rays between ancient trees, soft mist, lush detail, digital painting, fantasy illustration, cinematic composition',
  },
  {
    label: 'Retrato editorial',
    description: 'Fotografia realista em dunas douradas',
    prompt:
      'editorial portrait of an explorer in golden sand dunes, soft late afternoon light, realistic photography, 85mm lens, shallow depth of field, detailed skin texture, natural colors, sharp focus',
  },
];

export const EXAMPLE_PROMPT = PROMPT_EXAMPLES[0].prompt;

/** Sugestão de negativo em inglês (o CLIP do SD 1.5 entende inglês). */
export const DEFAULT_NEGATIVE_PROMPT =
  'low quality, worst quality, lowres, blurry, out of focus, deformed, disfigured, bad anatomy, bad hands, extra fingers, fused fingers, missing fingers, extra limbs, watermark, text, signature, jpeg artifacts';

export interface SelectOption {
  value: string;
  label: string;
  hint?: string;
}

export const SAMPLER_OPTIONS: readonly SelectOption[] = [
  { value: 'dpmpp_2m', label: 'DPM++ 2M', hint: 'Equilibrado e rápido (padrão)' },
  { value: 'dpmpp_2m_sde', label: 'DPM++ 2M SDE', hint: 'Mais detalhe, um pouco mais lento' },
  { value: 'dpmpp_3m_sde', label: 'DPM++ 3M SDE', hint: 'Muito detalhe' },
  { value: 'euler', label: 'Euler', hint: 'Simples e rápido' },
  { value: 'euler_ancestral', label: 'Euler ancestral', hint: 'Criativo e variado' },
  { value: 'heun', label: 'Heun', hint: 'Suave' },
];

export const SCHEDULER_OPTIONS: readonly SelectOption[] = [
  { value: 'karras', label: 'Karras', hint: 'Padrão recomendado' },
  { value: 'normal', label: 'Normal', hint: 'Clássico' },
  { value: 'exponential', label: 'Exponential', hint: 'Bom com SDE' },
  { value: 'sgm_uniform', label: 'SGM Uniform', hint: 'Uniforme' },
  { value: 'simple', label: 'Simple', hint: 'Direto' },
];

export interface StyleOption {
  id: string;
  label: string;
  description: string;
}

/** Estilos conhecidos; o backend aplica o sufixo em inglês ao prompt. */
export const STYLE_OPTIONS: readonly StyleOption[] = [
  { id: 'none', label: 'Automático', description: 'Usa apenas o prompt escrito por você.' },
  { id: 'realistic', label: 'Fotografia realista', description: 'Pele natural, lente 85mm, luz suave e foco nítido.' },
  { id: 'fantasy', label: 'Fantasia épica', description: 'Concept art épica, iluminação dramática e névoa volumétrica.' },
  { id: 'digital_art', label: 'Ilustração digital', description: 'Pinceladas detalhadas, cores vivas e acabamento de concept art.' },
  { id: 'cinematic', label: 'Cinematográfico', description: 'Still de cinema, lente anamórfica e cores tratadas.' },
  { id: 'anime', label: 'Anime', description: 'Visual de key art de anime, line art limpo e cores vibrantes.' },
  { id: 'editorial', label: 'Retrato editorial', description: 'Retrato de revista com luz natural e textura de pele detalhada.' },
];

export type QualityPresetId = 'fast' | 'standard' | 'max' | 'custom';

export interface QualityPreset {
  id: Exclude<QualityPresetId, 'custom'>;
  label: string;
  description: string;
}

export const QUALITY_PRESETS: readonly QualityPreset[] = [
  { id: 'fast', label: 'Rápida', description: '20 passos, sem Hires (~15–25 s).' },
  { id: 'standard', label: 'Padrão', description: '20 + 12 passos, Hires pixel 1,5× (~45–60 s).' },
  { id: 'max', label: 'Máxima', description: 'Hires 1,5× + upscale 2× (~2–3 min; uso eventual).' },
];

export const DETAIL_ENHANCE_OPTIONS: readonly SelectOption[] = [
  { value: 'off', label: 'Desligado', hint: 'Saída padrão do modelo' },
  { value: 'subtle', label: 'Suave (FreeU + RescaleCFG)', hint: 'Mais textura e contraste, custo 0 s' },
  { value: 'strong', label: 'Forte (FreeU + PAG + RescaleCFG)', hint: 'Foco e definição extras (~+15% tempo)' },
];

export const HIRES_MODE_OPTIONS: readonly SelectOption[] = [
  { value: 'auto', label: 'Automático (pixel-space)', hint: 'Usa upscaler + VAEEncodeTiled (mais nítido)' },
  { value: 'pixel', label: 'Pixel-space (mais nítido)', hint: 'Amplia imagem antes do refino' },
  { value: 'latent', label: 'Latente (clássico)', hint: 'Interpolação latente bislerp' },
];

export const STATUS_LABELS: Record<GenerationStatus, string> = {
  queued: 'Na fila',
  running: 'Gerando',
  completed: 'Concluída',
  failed: 'Falhou',
  cancelled: 'Cancelada',
};

export const STAGE_LABELS: Record<string, string> = {
  queued: 'Na fila',
  researching: 'Pesquisando na web (Tempest-AI)',
  preparing: 'Preparando modelo',
  base: 'Difusão base',
  hires: 'Refino Hires fix',
  vae: 'Decodificando VAE',
  upscale: 'Aplicando upscale',
  saving: 'Salvando imagem',
  completed: 'Concluída',
  failed: 'Falhou',
  cancelled: 'Cancelada',
};

export const STAGE_HINTS: Record<string, string> = {
  researching: 'Buscando referências visuais na web via Tempest-AI para enriquecer o prompt…',
  preparing: 'Carregando modelo na GPU e preparando o workflow.',
  base: 'Primeira passada de difusão na resolução base.',
  hires: 'Segunda passada latente (Hires fix) refinando detalhes.',
  vae: 'Decodificando a imagem com VAE — pode levar alguns segundos.',
  upscale: 'Aplicando upscale com Real-ESRGAN — pode levar 1 a 2 minutos.',
  saving: 'Gravando PNG com metadados e gerando miniatura… quase pronto!',
};

export const FAMILY_LABELS: Record<string, string> = {
  sd15: 'Stable Diffusion 1.5',
  sdxl: 'SDXL',
  sd3: 'Stable Diffusion 3',
  flux: 'FLUX',
  unknown: 'Desconhecida',
};

export const IMAGES_PAGE_SIZE = 24;
export const GENERATIONS_PAGE_SIZE = 12;
