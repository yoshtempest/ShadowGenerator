import type { GenerationStatus } from '../types';

/** Limites espelhados de `backend/app/constants.py`. */
export const LIMITS = {
  maxPromptLength: 2000,
  maxNegativePromptLength: 2000,
  minDimension: 256,
  maxDimension: 1536,
  dimensionStep: 8,
  maxPixels: 1024 * 1024,
  maxDiffusionDimension: 1536,
  maxDiffusionPixels: 1_800_000,
  maxOutputDimension: 2048,
  maxOutputPixels: 2048 * 2048,
  maxImagesPerJob: 4,
  minSeed: 0,
  maxSeed: 4294967295,
  minSteps: 1,
  maxSteps: 60,
  defaultSteps: 25,
  minCfg: 1,
  maxCfg: 20,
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
  defaultHiresScale: 1.5,
  minHiresDenoise: 0.2,
  maxHiresDenoise: 0.8,
  defaultHiresDenoise: 0.45,
  defaultHiresSteps: 15,
  upscaleFactors: [0, 2, 4] as const,
  maxLoras: 3,
  maxLoraStrength: 1.5,
  defaultLoraStrength: 0.8,
  clipTokenHint: 75,
} as const;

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
  { id: 'square-512', label: 'Quadrado', width: 512, height: 512, hint: 'Nativo SD 1.5' },
  { id: 'portrait-512', label: 'Retrato', width: 512, height: 768, hint: '3:4 nativo' },
  { id: 'landscape-512', label: 'Paisagem', width: 768, height: 512, hint: '4:3 nativo' },
  { id: 'square-768', label: 'Quadrado HD', width: 768, height: 768, hint: 'Mais detalhe' },
  { id: 'portrait-768', label: 'Retrato HD', width: 768, height: 1024, hint: '3:4' },
  { id: 'landscape-768', label: 'Paisagem HD', width: 1024, height: 768, hint: '4:3' },
  { id: 'square-1024', label: 'Quadrado máx.', width: 1024, height: 1024, hint: 'Máximo' },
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
  { value: 'dpmpp_2m', label: 'DPM++ 2M', hint: 'Equilibrado (padrão)' },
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
  { id: 'fast', label: 'Rápida', description: 'Sem segunda passada; mais rápida.' },
  { id: 'standard', label: 'Padrão', description: 'Hires fix 1,5× para mais detalhe.' },
  { id: 'max', label: 'Máxima', description: 'Hires fix 2× + upscale 2× com modelo.' },
];

export const STATUS_LABELS: Record<GenerationStatus, string> = {
  queued: 'Na fila',
  running: 'Gerando',
  completed: 'Concluída',
  failed: 'Falhou',
  cancelled: 'Cancelada',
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
