import type { GenerationStatus } from '../types';

/** Limites espelhados de `backend/app/constants.py`. */
export const LIMITS = {
  maxPromptLength: 2000,
  maxNegativePromptLength: 2000,
  minDimension: 256,
  maxDimension: 1536,
  dimensionStep: 8,
  maxPixels: 1024 * 1024,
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
} as const;

export const RANDOM_SEED = -1;

export interface ResolutionPreset {
  id: string;
  label: string;
  width: number;
  height: number;
  hint: string;
}

export const RESOLUTION_PRESETS: readonly ResolutionPreset[] = [
  { id: 'square-512', label: 'Quadrado', width: 512, height: 512, hint: 'Rápido' },
  { id: 'portrait-512', label: 'Retrato', width: 512, height: 768, hint: '3:4' },
  { id: 'landscape-512', label: 'Paisagem', width: 768, height: 512, hint: '4:3' },
  { id: 'square-768', label: 'Quadrado HD', width: 768, height: 768, hint: 'Nítido' },
  { id: 'portrait-768', label: 'Retrato HD', width: 768, height: 1024, hint: '3:4' },
  { id: 'landscape-768', label: 'Paisagem HD', width: 1024, height: 768, hint: '4:3' },
  { id: 'square-1024', label: 'Quadrado máx.', width: 1024, height: 1024, hint: 'Máximo' },
];

export const CUSTOM_RESOLUTION_ID = 'custom';

export interface PromptExample {
  label: string;
  prompt: string;
}

export const PROMPT_EXAMPLES: readonly PromptExample[] = [
  {
    label: 'Guerreiro dourado',
    prompt:
      'Crie um guerreiro medieval utilizando uma armadura dourada, segurando uma espada flamejante, em um cenário sombrio.',
  },
  {
    label: 'Cidade neon',
    prompt:
      'Cidade futurista sob chuva à noite, letreiros de neon refletindo no asfalto molhado, cinematográfico, altamente detalhado.',
  },
  {
    label: 'Floresta mágica',
    prompt:
      'Floresta encantada ao amanhecer, cogumelos bioluminescentes, raios de luz entre as árvores, névoa suave, pintura digital.',
  },
  {
    label: 'Retrato editorial',
    prompt:
      'Retrato editorial de uma exploradora em um deserto de dunas douradas, luz suave do fim da tarde, fotografia realista, 85mm.',
  },
];

export const EXAMPLE_PROMPT = PROMPT_EXAMPLES[0].prompt;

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

export const DEFAULT_NEGATIVE_PROMPT = 'baixa qualidade, borrado, deformado, texto, marca d’água';
