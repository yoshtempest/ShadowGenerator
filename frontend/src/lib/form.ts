import {
  CUSTOM_RESOLUTION_ID,
  LIMITS,
  RESOLUTION_PRESETS,
  type ResolutionPreset,
} from './constants';
import type { GenerationRequest, ImageOut } from '../types';
import { friendlyModelName } from './format';

export const FORM_STORAGE_KEY = 'shadowgenerator.composer.v1';

export type SeedMode = 'random' | 'fixed';

export interface ComposerForm {
  prompt: string;
  negativePrompt: string;
  model: string;
  resolutionId: string;
  customWidth: string;
  customHeight: string;
  count: number;
  seedMode: SeedMode;
  seedValue: string;
  steps: number;
  cfg: number;
  advancedOpen: boolean;
}

export const DEFAULT_FORM: ComposerForm = {
  prompt: '',
  negativePrompt: '',
  model: '',
  resolutionId: 'square-512',
  customWidth: String(LIMITS.defaultWidth),
  customHeight: String(LIMITS.defaultHeight),
  count: LIMITS.defaultCount,
  seedMode: 'random',
  seedValue: '',
  steps: LIMITS.defaultSteps,
  cfg: LIMITS.defaultCfg,
  advancedOpen: false,
};

function clampInteger(value: unknown, fallback: number, min: number, max: number): number {
  if (typeof value !== 'number' || !Number.isFinite(value)) return fallback;
  const rounded = Math.round(value);
  if (rounded < min || rounded > max) return fallback;
  return rounded;
}

/** Aceita apenas dados previsíveis do localStorage e cai nos padrões quando necessário. */
export function sanitizeForm(input: unknown): ComposerForm {
  if (typeof input !== 'object' || input === null) return { ...DEFAULT_FORM };
  const raw = input as Record<string, unknown>;

  const presetIds = new Set(RESOLUTION_PRESETS.map((preset) => preset.id));
  const resolutionId =
    typeof raw.resolutionId === 'string' &&
    (presetIds.has(raw.resolutionId) || raw.resolutionId === CUSTOM_RESOLUTION_ID)
      ? raw.resolutionId
      : DEFAULT_FORM.resolutionId;

  const digits = (value: unknown, maxLength: number, fallback: string): string => {
    if (typeof value !== 'string') return fallback;
    const trimmed = value.trim();
    return /^\d*$/.test(trimmed) && trimmed.length <= maxLength ? trimmed : fallback;
  };

  const cfg =
    typeof raw.cfg === 'number' && Number.isFinite(raw.cfg)
      ? Math.min(LIMITS.maxCfg, Math.max(LIMITS.minCfg, Math.round(raw.cfg * 2) / 2))
      : DEFAULT_FORM.cfg;

  return {
    prompt: typeof raw.prompt === 'string' ? raw.prompt.slice(0, LIMITS.maxPromptLength) : '',
    negativePrompt:
      typeof raw.negativePrompt === 'string'
        ? raw.negativePrompt.slice(0, LIMITS.maxNegativePromptLength)
        : '',
    model: typeof raw.model === 'string' ? raw.model.slice(0, 255) : '',
    resolutionId,
    customWidth: digits(raw.customWidth, 4, DEFAULT_FORM.customWidth),
    customHeight: digits(raw.customHeight, 4, DEFAULT_FORM.customHeight),
    count: clampInteger(raw.count, DEFAULT_FORM.count, 1, LIMITS.maxImagesPerJob),
    seedMode: raw.seedMode === 'fixed' ? 'fixed' : 'random',
    seedValue: digits(raw.seedValue, 10, ''),
    steps: clampInteger(raw.steps, DEFAULT_FORM.steps, LIMITS.minSteps, LIMITS.maxSteps),
    cfg,
    advancedOpen: raw.advancedOpen === true,
  };
}

export function loadForm(): ComposerForm {
  try {
    const stored = window.localStorage.getItem(FORM_STORAGE_KEY);
    if (!stored) return { ...DEFAULT_FORM };
    return sanitizeForm(JSON.parse(stored));
  } catch {
    return { ...DEFAULT_FORM };
  }
}

export function saveForm(form: ComposerForm): void {
  try {
    window.localStorage.setItem(FORM_STORAGE_KEY, JSON.stringify(form));
  } catch {
    // Armazenamento indisponível (navegação privada, cota etc.): segue sem persistir.
  }
}

export function presetById(id: string): ResolutionPreset | undefined {
  return RESOLUTION_PRESETS.find((preset) => preset.id === id);
}

export function resolveDimensions(form: Pick<ComposerForm, 'resolutionId' | 'customWidth' | 'customHeight'>): {
  width: number;
  height: number;
} {
  const preset = presetById(form.resolutionId);
  if (preset) return { width: preset.width, height: preset.height };
  return { width: Number(form.customWidth), height: Number(form.customHeight) };
}

/** Retorna o preset equivalente quando as dimensões coincidem com um atalho. */
export function findPresetForDimensions(width: number, height: number): ResolutionPreset | undefined {
  return RESOLUTION_PRESETS.find(
    (preset) => preset.width === width && preset.height === height,
  );
}

export function parseSeedValue(value: string): number | null {
  const trimmed = value.trim();
  if (!/^\d{1,10}$/.test(trimmed)) return null;
  const parsed = Number(trimmed);
  if (!Number.isSafeInteger(parsed) || parsed < LIMITS.minSeed || parsed > LIMITS.maxSeed) {
    return null;
  }
  return parsed;
}

export function buildGenerationRequest(form: ComposerForm): GenerationRequest {
  const { width, height } = resolveDimensions(form);
  const seed = form.seedMode === 'fixed' ? (parseSeedValue(form.seedValue) ?? -1) : -1;
  const payload: GenerationRequest = {
    prompt: form.prompt.trim(),
    negative_prompt: form.negativePrompt.trim(),
    width,
    height,
    count: form.count,
    seed,
    steps: form.steps,
    cfg: form.cfg,
    mode: 'txt2img',
  };
  if (form.model) payload.model = form.model;
  return payload;
}

export function applyImageToForm(current: ComposerForm, image: ImageOut): ComposerForm {
  const preset = findPresetForDimensions(image.width, image.height);
  return {
    ...current,
    prompt: image.prompt,
    negativePrompt: image.negative_prompt,
    model: image.model,
    resolutionId: preset ? preset.id : CUSTOM_RESOLUTION_ID,
    customWidth: String(image.width),
    customHeight: String(image.height),
    count: 1,
    seedMode: 'fixed',
    seedValue: String(image.seed),
    steps: image.steps,
    cfg: image.cfg,
    advancedOpen: true,
  };
}

export function describeModelSet(names: string[]): string {
  return names.join(', ');
}

/** Usado em textos de acessibilidade e resumos. */
export function modelOptionLabel(model: {
  name: string;
  supported: boolean;
  display_name: string;
}): string {
  return model.supported
    ? `${friendlyModelName(model)} · ${model.name}`
    : `${model.display_name || model.name} · em breve`;
}
