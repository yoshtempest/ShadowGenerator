import {
  CUSTOM_RESOLUTION_ID,
  DEFAULT_NEGATIVE_PROMPT,
  EMBEDDED_VAE,
  LIMITS,
  RESOLUTION_PRESETS,
  SAMPLER_OPTIONS,
  SCHEDULER_OPTIONS,
  STYLE_OPTIONS,
  type QualityPresetId,
  type ResolutionPreset,
} from './constants';
import type { GenerationRequest, ImageOut } from '../types';
import { friendlyModelName } from './format';

// A versão 2 do formulário adiciona estilo, VAE, hires, upscale, LoRA e amostragem.
export const FORM_STORAGE_KEY = 'shadowgenerator.composer.v1';

export type SeedMode = 'random' | 'fixed';

export interface LoraFormEntry {
  name: string;
  strengthModel: number;
  strengthClip: number;
}

export interface ComposerForm {
  prompt: string;
  negativePrompt: string;
  model: string;
  style: string;
  resolutionId: string;
  customWidth: string;
  customHeight: string;
  count: number;
  seedMode: SeedMode;
  seedValue: string;
  steps: number;
  cfg: number;
  sampler: string;
  scheduler: string;
  clipSkip: number;
  vae: string;
  hiresFix: boolean;
  hiresScale: number;
  hiresDenoise: number;
  hiresSteps: number;
  upscaleFactor: number;
  upscaler: string;
  loras: LoraFormEntry[];
  advancedOpen: boolean;
}

export const DEFAULT_FORM: ComposerForm = {
  prompt: '',
  negativePrompt: DEFAULT_NEGATIVE_PROMPT,
  model: '',
  style: 'none',
  resolutionId: 'square-512',
  customWidth: String(LIMITS.defaultWidth),
  customHeight: String(LIMITS.defaultHeight),
  count: LIMITS.defaultCount,
  seedMode: 'random',
  seedValue: '',
  steps: LIMITS.defaultSteps,
  cfg: LIMITS.defaultCfg,
  sampler: LIMITS.defaultSampler,
  scheduler: LIMITS.defaultScheduler,
  clipSkip: LIMITS.defaultClipSkip,
  vae: 'auto',
  hiresFix: true,
  hiresScale: LIMITS.defaultHiresScale,
  hiresDenoise: LIMITS.defaultHiresDenoise,
  hiresSteps: LIMITS.defaultHiresSteps,
  upscaleFactor: 0,
  upscaler: '',
  loras: [],
  advancedOpen: false,
};

function cloneDefault(): ComposerForm {
  return { ...DEFAULT_FORM, loras: [] };
}

function clampInteger(value: unknown, fallback: number, min: number, max: number): number {
  if (typeof value !== 'number' || !Number.isFinite(value)) return fallback;
  const rounded = Math.round(value);
  if (rounded < min || rounded > max) return fallback;
  return rounded;
}

function clampNumber(
  value: unknown,
  fallback: number,
  min: number,
  max: number,
  decimals = 2,
): number {
  if (typeof value !== 'number' || !Number.isFinite(value)) return fallback;
  const clamped = Math.min(max, Math.max(min, value));
  const factor = 10 ** decimals;
  return Math.round(clamped * factor) / factor;
}

const STYLE_IDS = new Set(STYLE_OPTIONS.map((item) => item.id));
const SAMPLER_VALUES = new Set(SAMPLER_OPTIONS.map((item) => item.value));
const SCHEDULER_VALUES = new Set(SCHEDULER_OPTIONS.map((item) => item.value));

function sanitizeLoras(value: unknown): LoraFormEntry[] {
  if (!Array.isArray(value)) return [];
  const result: LoraFormEntry[] = [];
  const seen = new Set<string>();
  for (const item of value) {
    if (typeof item !== 'object' || item === null) continue;
    const raw = item as Record<string, unknown>;
    const name = typeof raw.name === 'string' ? raw.name.trim().slice(0, 255) : '';
    if (!name || seen.has(name)) continue;
    seen.add(name);
    result.push({
      name,
      strengthModel: clampNumber(
        raw.strengthModel,
        LIMITS.defaultLoraStrength,
        0,
        LIMITS.maxLoraStrength,
      ),
      strengthClip: clampNumber(
        raw.strengthClip,
        LIMITS.defaultLoraStrength,
        0,
        LIMITS.maxLoraStrength,
      ),
    });
    if (result.length >= LIMITS.maxLoras) break;
  }
  return result;
}

/** Aceita apenas dados previsíveis do localStorage e cai nos padrões quando necessário. */
export function sanitizeForm(input: unknown): ComposerForm {
  if (typeof input !== 'object' || input === null) return cloneDefault();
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

  const legacy = raw.style === undefined && raw.hiresFix === undefined;
  let negativePrompt =
    typeof raw.negativePrompt === 'string'
      ? raw.negativePrompt.slice(0, LIMITS.maxNegativePromptLength)
      : DEFAULT_FORM.negativePrompt;
  if (legacy && negativePrompt.trim() === '') negativePrompt = DEFAULT_FORM.negativePrompt;

  const style =
    typeof raw.style === 'string' && STYLE_IDS.has(raw.style) ? raw.style : DEFAULT_FORM.style;
  const sampler =
    typeof raw.sampler === 'string' && SAMPLER_VALUES.has(raw.sampler)
      ? raw.sampler
      : DEFAULT_FORM.sampler;
  const scheduler =
    typeof raw.scheduler === 'string' && SCHEDULER_VALUES.has(raw.scheduler)
      ? raw.scheduler
      : DEFAULT_FORM.scheduler;
  const upscaleFactor =
    typeof raw.upscaleFactor === 'number' &&
    (LIMITS.upscaleFactors as readonly number[]).includes(raw.upscaleFactor)
      ? raw.upscaleFactor
      : DEFAULT_FORM.upscaleFactor;

  return {
    prompt: typeof raw.prompt === 'string' ? raw.prompt.slice(0, LIMITS.maxPromptLength) : '',
    negativePrompt,
    model: typeof raw.model === 'string' ? raw.model.slice(0, 255) : '',
    style,
    resolutionId,
    customWidth: digits(raw.customWidth, 4, DEFAULT_FORM.customWidth),
    customHeight: digits(raw.customHeight, 4, DEFAULT_FORM.customHeight),
    count: clampInteger(raw.count, DEFAULT_FORM.count, 1, LIMITS.maxImagesPerJob),
    seedMode: raw.seedMode === 'fixed' ? 'fixed' : 'random',
    seedValue: digits(raw.seedValue, 10, ''),
    steps: clampInteger(raw.steps, DEFAULT_FORM.steps, LIMITS.minSteps, LIMITS.maxSteps),
    cfg,
    sampler,
    scheduler,
    clipSkip: clampInteger(
      raw.clipSkip,
      DEFAULT_FORM.clipSkip,
      LIMITS.minClipSkip,
      LIMITS.maxClipSkip,
    ),
    vae:
      typeof raw.vae === 'string' && raw.vae.trim() && raw.vae.length <= 255
        ? raw.vae.trim()
        : DEFAULT_FORM.vae,
    hiresFix: typeof raw.hiresFix === 'boolean' ? raw.hiresFix : DEFAULT_FORM.hiresFix,
    hiresScale: clampNumber(
      raw.hiresScale,
      DEFAULT_FORM.hiresScale,
      LIMITS.minHiresScale,
      LIMITS.maxHiresScale,
    ),
    hiresDenoise: clampNumber(
      raw.hiresDenoise,
      DEFAULT_FORM.hiresDenoise,
      LIMITS.minHiresDenoise,
      LIMITS.maxHiresDenoise,
    ),
    hiresSteps: clampInteger(
      raw.hiresSteps,
      DEFAULT_FORM.hiresSteps,
      LIMITS.minSteps,
      LIMITS.maxSteps,
    ),
    upscaleFactor,
    upscaler: typeof raw.upscaler === 'string' ? raw.upscaler.slice(0, 255) : '',
    loras: sanitizeLoras(raw.loras),
    advancedOpen: raw.advancedOpen === true,
  };
}

export function loadForm(): ComposerForm {
  try {
    const stored = window.localStorage.getItem(FORM_STORAGE_KEY);
    if (!stored) return cloneDefault();
    return sanitizeForm(JSON.parse(stored));
  } catch {
    return cloneDefault();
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

export function resolveDimensions(
  form: Pick<ComposerForm, 'resolutionId' | 'customWidth' | 'customHeight'>,
): {
  width: number;
  height: number;
} {
  const preset = presetById(form.resolutionId);
  if (preset) return { width: preset.width, height: preset.height };
  return { width: Number(form.customWidth), height: Number(form.customHeight) };
}

/** Retorna o preset equivalente quando as dimensões coincidem com um atalho. */
export function findPresetForDimensions(
  width: number,
  height: number,
): ResolutionPreset | undefined {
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

// ------------------------------------------------------------------ plano de renderização
export interface RenderPlan {
  baseWidth: number;
  baseHeight: number;
  diffusionWidth: number;
  diffusionHeight: number;
  outputWidth: number;
  outputHeight: number;
}

function roundToStep(value: number, step = LIMITS.dimensionStep): number {
  return Math.max(step, Math.round(value / step) * step);
}

function floorToStep(value: number, step = LIMITS.dimensionStep): number {
  return Math.max(step, Math.floor(value / step) * step);
}

export function clampOutputDimensions(width: number, height: number): [number, number] {
  let scale = 1;
  if (Math.max(width, height) > LIMITS.maxOutputDimension) {
    scale = Math.min(scale, LIMITS.maxOutputDimension / Math.max(width, height));
  }
  if (width * height * scale * scale > LIMITS.maxOutputPixels) {
    scale = Math.min(scale, Math.sqrt(LIMITS.maxOutputPixels / (width * height)));
  }
  if (scale >= 1) return [width, height];
  let scaledWidth = floorToStep(width * scale);
  let scaledHeight = floorToStep(height * scale);
  while (
    scaledWidth > LIMITS.maxOutputDimension ||
    scaledHeight > LIMITS.maxOutputDimension ||
    scaledWidth * scaledHeight > LIMITS.maxOutputPixels
  ) {
    scaledWidth = Math.max(LIMITS.dimensionStep, scaledWidth - LIMITS.dimensionStep);
    scaledHeight = Math.max(LIMITS.dimensionStep, scaledHeight - LIMITS.dimensionStep);
  }
  return [scaledWidth, scaledHeight];
}

export function computeRenderPlan(
  width: number,
  height: number,
  options: { hiresFix: boolean; hiresScale: number; upscaleFactor: number },
): RenderPlan {
  const diffusionWidth = options.hiresFix ? roundToStep(width * options.hiresScale) : width;
  const diffusionHeight = options.hiresFix ? roundToStep(height * options.hiresScale) : height;
  const [outputWidth, outputHeight] =
    options.upscaleFactor > 0
      ? clampOutputDimensions(
          diffusionWidth * options.upscaleFactor,
          diffusionHeight * options.upscaleFactor,
        )
      : [diffusionWidth, diffusionHeight];
  return {
    baseWidth: width,
    baseHeight: height,
    diffusionWidth,
    diffusionHeight,
    outputWidth,
    outputHeight,
  };
}

export function planForForm(form: ComposerForm): RenderPlan {
  const { width, height } = resolveDimensions(form);
  return computeRenderPlan(width, height, {
    hiresFix: form.hiresFix,
    hiresScale: form.hiresScale,
    upscaleFactor: form.upscaleFactor,
  });
}

export function diffusionExceedsLimit(plan: RenderPlan): boolean {
  return (
    plan.diffusionWidth > LIMITS.maxDiffusionDimension ||
    plan.diffusionHeight > LIMITS.maxDiffusionDimension ||
    plan.diffusionWidth * plan.diffusionHeight > LIMITS.maxDiffusionPixels
  );
}

// ------------------------------------------------------------------ qualidade / estilo
export function qualityPresetPatch(
  preset: Exclude<QualityPresetId, 'custom'>,
  hasUpscaler: boolean,
): Partial<ComposerForm> {
  if (preset === 'fast') return { hiresFix: false, upscaleFactor: 0 };
  if (preset === 'standard') {
    return {
      hiresFix: true,
      hiresScale: LIMITS.defaultHiresScale,
      hiresDenoise: LIMITS.defaultHiresDenoise,
      hiresSteps: LIMITS.defaultHiresSteps,
      upscaleFactor: 0,
    };
  }
  return {
    hiresFix: true,
    hiresScale: 2,
    hiresDenoise: LIMITS.defaultHiresDenoise,
    hiresSteps: LIMITS.defaultHiresSteps,
    upscaleFactor: hasUpscaler ? 2 : 0,
  };
}

export function detectQualityPreset(form: ComposerForm): QualityPresetId {
  if (!form.hiresFix && form.upscaleFactor === 0) return 'fast';
  if (form.hiresFix && form.upscaleFactor > 0) return 'max';
  if (
    form.hiresFix &&
    form.hiresScale === LIMITS.defaultHiresScale &&
    form.hiresDenoise === LIMITS.defaultHiresDenoise &&
    form.hiresSteps === LIMITS.defaultHiresSteps &&
    form.upscaleFactor === 0
  ) {
    return 'standard';
  }
  return 'custom';
}

/** Estimativa de tokens do CLIP (regra prática; o tokenizador real divide palavras). */
export function estimateClipTokens(text: string): number {
  const words = text.trim().split(/[\s,;]+/).filter(Boolean);
  if (words.length === 0) return 0;
  return Math.ceil(words.length * 1.3);
}

export function composeBuilderPrompt(parts: Array<string | null | undefined>): string {
  return parts
    .map((part) => (part ?? '').trim().replace(/^[,.\s]+|[,.\s]+$/g, ''))
    .filter(Boolean)
    .join(', ');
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
    sampler: form.sampler,
    scheduler: form.scheduler,
    clip_skip: form.clipSkip,
    style: form.style,
    vae: form.vae || 'auto',
    hires_fix: form.hiresFix,
    hires_scale: form.hiresScale,
    hires_denoise: form.hiresDenoise,
    hires_steps: form.hiresSteps,
    upscale_factor: form.upscaleFactor,
    loras: form.loras.map((lora) => ({
      name: lora.name,
      strength_model: lora.strengthModel,
      strength_clip: lora.strengthClip,
    })),
  };
  if (form.model) payload.model = form.model;
  if (form.upscaleFactor > 0 && form.upscaler) payload.upscaler = form.upscaler;
  return payload;
}

export function applyImageToForm(current: ComposerForm, image: ImageOut): ComposerForm {
  const baseWidth = image.base_width ?? image.width;
  const baseHeight = image.base_height ?? image.height;
  const preset = findPresetForDimensions(baseWidth, baseHeight);
  const style = STYLE_IDS.has(image.style) ? image.style : 'none';
  const sampler = SAMPLER_VALUES.has(image.sampler) ? image.sampler : LIMITS.defaultSampler;
  const scheduler = SCHEDULER_VALUES.has(image.scheduler)
    ? image.scheduler
    : LIMITS.defaultScheduler;
  const vae = image.vae || EMBEDDED_VAE;
  const loras = (image.loras ?? []).slice(0, LIMITS.maxLoras).map((lora) => ({
    name: lora.name,
    strengthModel: lora.strength_model,
    strengthClip: lora.strength_clip,
  }));
  return {
    ...current,
    prompt: image.original_prompt ?? image.prompt,
    negativePrompt: image.original_negative_prompt ?? image.negative_prompt,
    model: image.model,
    style,
    resolutionId: preset ? preset.id : CUSTOM_RESOLUTION_ID,
    customWidth: String(baseWidth),
    customHeight: String(baseHeight),
    count: 1,
    seedMode: 'fixed',
    seedValue: String(image.seed),
    steps: image.steps,
    cfg: image.cfg,
    sampler,
    scheduler,
    clipSkip: image.clip_skip ?? LIMITS.defaultClipSkip,
    vae: vae === '' ? 'auto' : vae,
    hiresFix: image.hires_fix ?? false,
    hiresScale: image.hires_scale ?? LIMITS.defaultHiresScale,
    hiresDenoise: image.hires_denoise ?? LIMITS.defaultHiresDenoise,
    hiresSteps: image.hires_steps ?? LIMITS.defaultHiresSteps,
    upscaleFactor: image.upscale_factor ?? 0,
    upscaler: image.upscaler ?? '',
    loras,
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
