import {
  CUSTOM_RESOLUTION_ID,
  DEFAULT_NEGATIVE_PROMPT,
  DEFAULT_PROFILE_LIMITS,
  EMBEDDED_VAE,
  LIMITS,
  RESOLUTION_PRESETS,
  SAMPLER_OPTIONS,
  SCHEDULER_OPTIONS,
  STYLE_OPTIONS,
  type QualityPresetId,
  type ResolutionPreset,
} from './constants';
import type { GenerationRequest, ImageOut, ProfileLimits } from '../types';
import { friendlyModelName } from './format';

export const FORM_STORAGE_KEY = 'shadowgenerator.composer.v1';

export type SeedMode = 'random' | 'fixed';
export type GenerationMode = 'txt2img' | 'img2img';
export type HiresMode = 'auto' | 'pixel' | 'latent';
export type DetailEnhanceMode = 'off' | 'subtle' | 'strong';

export interface LoraFormEntry {
  name: string;
  strengthModel: number;
  strengthClip: number;
}

export interface ComposerForm {
  mode: GenerationMode;
  sourceImageId: string | null;
  sourceImageUrl: string | null;
  denoise: number;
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
  hiresMode: HiresMode;
  detailEnhance: DetailEnhanceMode;
  sharpen: boolean;
  webSearch: boolean;
  upscaleFactor: number;
  upscaler: string;
  loras: LoraFormEntry[];
  advancedOpen: boolean;
}

export const DEFAULT_FORM: ComposerForm = {
  mode: 'txt2img',
  sourceImageId: null,
  sourceImageUrl: null,
  denoise: LIMITS.defaultImg2ImgDenoise,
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
  hiresMode: 'auto',
  detailEnhance: 'subtle',
  sharpen: true,
  webSearch: false,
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

  const hiresMode: HiresMode =
    raw.hiresMode === 'pixel' || raw.hiresMode === 'latent' || raw.hiresMode === 'auto'
      ? raw.hiresMode
      : DEFAULT_FORM.hiresMode;
  const detailEnhance: DetailEnhanceMode =
    raw.detailEnhance === 'off' || raw.detailEnhance === 'subtle' || raw.detailEnhance === 'strong'
      ? raw.detailEnhance
      : DEFAULT_FORM.detailEnhance;

  return {
    mode: 'txt2img',
    sourceImageId: null,
    sourceImageUrl: null,
    denoise: clampNumber(
      raw.denoise,
      DEFAULT_FORM.denoise,
      LIMITS.minImg2ImgDenoise,
      LIMITS.maxImg2ImgDenoise,
    ),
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
    steps: clampInteger(raw.steps, DEFAULT_FORM.steps, LIMITS.minSteps, LIMITS.maxStepsAbsolute),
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
      LIMITS.maxStepsAbsolute,
    ),
    hiresMode,
    detailEnhance,
    sharpen: typeof raw.sharpen === 'boolean' ? raw.sharpen : DEFAULT_FORM.sharpen,
    webSearch: raw.webSearch === true,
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

export interface CostEstimate {
  estimatedSeconds: number;
  estimatedVramGb: number;
  estimatedRamGb: number;
  risk: 'fast' | 'moderate' | 'heavy';
}

function roundToStep(value: number, step = LIMITS.dimensionStep): number {
  return Math.max(step, Math.round(value / step) * step);
}

function floorToStep(value: number, step = LIMITS.dimensionStep): number {
  return Math.max(step, Math.floor(value / step) * step);
}

export function clampOutputDimensions(
  width: number,
  height: number,
  limits: ProfileLimits = DEFAULT_PROFILE_LIMITS,
): [number, number] {
  let scale = 1;
  if (Math.max(width, height) > limits.max_output_dimension) {
    scale = Math.min(scale, limits.max_output_dimension / Math.max(width, height));
  }
  if (width * height * scale * scale > limits.max_output_pixels) {
    scale = Math.min(scale, Math.sqrt(limits.max_output_pixels / (width * height)));
  }
  if (scale >= 1) return [width, height];
  let scaledWidth = floorToStep(width * scale);
  let scaledHeight = floorToStep(height * scale);
  while (
    scaledWidth > limits.max_output_dimension ||
    scaledHeight > limits.max_output_dimension ||
    scaledWidth * scaledHeight > limits.max_output_pixels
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
  limits: ProfileLimits = DEFAULT_PROFILE_LIMITS,
): RenderPlan {
  const diffusionWidth = options.hiresFix ? roundToStep(width * options.hiresScale) : width;
  const diffusionHeight = options.hiresFix ? roundToStep(height * options.hiresScale) : height;
  const [outputWidth, outputHeight] =
    options.upscaleFactor > 0
      ? clampOutputDimensions(
          diffusionWidth * options.upscaleFactor,
          diffusionHeight * options.upscaleFactor,
          limits,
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

export function planForForm(
  form: ComposerForm,
  limits: ProfileLimits = DEFAULT_PROFILE_LIMITS,
): RenderPlan {
  const { width, height } = resolveDimensions(form);
  return computeRenderPlan(
    width,
    height,
    {
      hiresFix: form.hiresFix,
      hiresScale: form.hiresScale,
      upscaleFactor: form.upscaleFactor,
    },
    limits,
  );
}

export function diffusionExceedsLimit(
  plan: RenderPlan,
  limits: ProfileLimits = DEFAULT_PROFILE_LIMITS,
): boolean {
  return (
    plan.diffusionWidth > limits.max_diffusion_dimension ||
    plan.diffusionHeight > limits.max_diffusion_dimension ||
    plan.diffusionWidth * plan.diffusionHeight > limits.max_diffusion_pixels
  );
}

/** Estimativa de tempo e memória calibrada para GTX 1660 SUPER (6 GB) / 8 GB RAM. */
export function estimateGenerationCost(
  form: ComposerForm,
  limits: ProfileLimits = DEFAULT_PROFILE_LIMITS,
): CostEstimate {
  const plan = planForForm(form, limits);
  const safeBaseW = Number.isFinite(plan.baseWidth) && plan.baseWidth > 0 ? plan.baseWidth : 512;
  const safeBaseH = Number.isFinite(plan.baseHeight) && plan.baseHeight > 0 ? plan.baseHeight : 512;
  const safeDiffW =
    Number.isFinite(plan.diffusionWidth) && plan.diffusionWidth > 0 ? plan.diffusionWidth : safeBaseW;
  const safeDiffH =
    Number.isFinite(plan.diffusionHeight) && plan.diffusionHeight > 0 ? plan.diffusionHeight : safeBaseH;

  const baseRatio = (safeBaseW * safeBaseH) / (512 * 512);
  const diffRatio = (safeDiffW * safeDiffH) / (512 * 512);
  const samplerFactor =
    form.sampler.includes('sde') || form.sampler === 'heun' ? 1.15 : 1.0;

  const baseSeconds = form.steps * (0.75 * baseRatio ** 1.15) * samplerFactor;
  const pagFactor = form.detailEnhance === 'strong' ? 1.15 : 1.0;
  const hiresUpscaleOverhead = form.hiresFix && form.hiresMode !== 'latent' ? 5 : 0;
  const hiresSeconds = form.hiresFix
    ? form.hiresSteps * (0.85 * diffRatio ** 1.35) * samplerFactor + hiresUpscaleOverhead
    : 0;
  const vaeSeconds = 2 + 1.5 * diffRatio;
  const upscaleSeconds = form.upscaleFactor > 0 ? 18 * diffRatio ** 1.15 : 0;
  const perImage = (baseSeconds + hiresSeconds) * pagFactor + vaeSeconds + upscaleSeconds + 2;
  const estimatedSeconds = Math.max(5, Math.round(perImage * Math.max(1, form.count)));

  const estimatedVramGb = Math.min(
    5.9,
    Math.round(
      (3.6 +
        0.45 * Math.min(diffRatio, 4) +
        (form.hiresFix ? 0.35 : 0) +
        (form.upscaleFactor > 0 ? 0.3 : 0)) *
        10,
    ) / 10,
  );
  const estimatedRamGb =
    Math.round(
      (2.4 + 0.25 * Math.min(diffRatio, 4) + (form.upscaleFactor > 0 ? 0.45 : 0)) * 10,
    ) / 10;

  const risk: CostEstimate['risk'] =
    estimatedSeconds <= 60 ? 'fast' : estimatedSeconds <= 120 ? 'moderate' : 'heavy';

  return { estimatedSeconds, estimatedVramGb, estimatedRamGb, risk };
}

// ------------------------------------------------------------------ qualidade / estilo
export function qualityPresetPatch(
  preset: Exclude<QualityPresetId, 'custom'>,
  hasUpscaler: boolean,
): Partial<ComposerForm> {
  if (preset === 'fast') {
    return {
      steps: LIMITS.defaultSteps,
      hiresFix: false,
      upscaleFactor: 0,
    };
  }
  if (preset === 'standard') {
    return {
      steps: LIMITS.defaultSteps,
      hiresFix: true,
      hiresScale: LIMITS.defaultHiresScale,
      hiresDenoise: LIMITS.defaultHiresDenoise,
      hiresSteps: LIMITS.defaultHiresSteps,
      upscaleFactor: 0,
    };
  }
  // Máxima: Hires 1,5× + upscale 2× sem dobrar passos nem estourar 6 GB.
  return {
    steps: LIMITS.defaultSteps,
    hiresFix: true,
    hiresScale: LIMITS.defaultHiresScale,
    hiresDenoise: LIMITS.defaultHiresDenoise,
    hiresSteps: LIMITS.defaultHiresSteps,
    upscaleFactor: hasUpscaler ? 2 : 0,
    count: 1,
  };
}

export function detectQualityPreset(form: ComposerForm): QualityPresetId {
  if (!form.hiresFix && form.upscaleFactor === 0) return 'fast';
  if (
    form.hiresFix &&
    form.hiresScale === LIMITS.defaultHiresScale &&
    form.upscaleFactor > 0
  ) {
    return 'max';
  }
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
  const isImg2Img = form.mode === 'img2img' && Boolean(form.sourceImageId);
  const payload: GenerationRequest = {
    prompt: form.prompt.trim(),
    negative_prompt: form.negativePrompt.trim(),
    width,
    height,
    count: form.count,
    seed,
    steps: form.steps,
    cfg: form.cfg,
    mode: isImg2Img ? 'img2img' : 'txt2img',
    sampler: form.sampler,
    scheduler: form.scheduler,
    clip_skip: form.clipSkip,
    style: form.style,
    vae: form.vae || 'auto',
    hires_fix: form.hiresFix,
    hires_scale: form.hiresScale,
    hires_denoise: form.hiresDenoise,
    hires_steps: form.hiresSteps,
    hires_mode: form.hiresMode,
    detail_enhance: form.detailEnhance,
    sharpen: form.sharpen,
    web_search: form.webSearch,
    upscale_factor: form.upscaleFactor,
    loras: form.loras.map((lora) => ({
      name: lora.name,
      strength_model: lora.strengthModel,
      strength_clip: lora.strengthClip,
    })),
  };
  if (isImg2Img && form.sourceImageId) {
    payload.source_image_id = form.sourceImageId;
    payload.denoise = form.denoise;
  }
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
  const hiresMode: HiresMode =
    image.hires_mode === 'pixel' || image.hires_mode === 'latent' || image.hires_mode === 'auto'
      ? image.hires_mode
      : 'auto';
  const detailEnhance: DetailEnhanceMode =
    image.detail_enhance === 'off' ||
    image.detail_enhance === 'subtle' ||
    image.detail_enhance === 'strong'
      ? image.detail_enhance
      : current.detailEnhance;
  const loras = (image.loras ?? []).slice(0, LIMITS.maxLoras).map((lora) => ({
    name: lora.name,
    strengthModel: lora.strength_model,
    strengthClip: lora.strength_clip,
  }));
  return {
    ...current,
    mode: 'txt2img',
    sourceImageId: null,
    sourceImageUrl: null,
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
    steps: Math.min(LIMITS.maxStepsAbsolute, Math.max(LIMITS.minSteps, image.steps)),
    cfg: Math.min(LIMITS.maxCfg, Math.max(LIMITS.minCfg, image.cfg)),
    sampler,
    scheduler,
    clipSkip: image.clip_skip ?? LIMITS.defaultClipSkip,
    vae: vae === '' ? 'auto' : vae,
    hiresFix: image.hires_fix ?? false,
    hiresScale: image.hires_scale ?? LIMITS.defaultHiresScale,
    hiresDenoise: image.hires_denoise ?? LIMITS.defaultHiresDenoise,
    hiresSteps: image.hires_steps ?? LIMITS.defaultHiresSteps,
    hiresMode,
    detailEnhance,
    sharpen: image.sharpen ?? current.sharpen,
    webSearch: Boolean(image.web_search || image.web_research),
    upscaleFactor: image.upscale_factor ?? 0,
    upscaler: image.upscaler ?? '',
    loras,
    advancedOpen: true,
  };
}

export function applyImageAsImg2Img(current: ComposerForm, image: ImageOut): ComposerForm {
  const reused = applyImageToForm(current, image);
  const targetWidth = Math.min(1024, Math.max(LIMITS.minDimension, Math.round(image.width / 8) * 8));
  const targetHeight = Math.min(1024, Math.max(LIMITS.minDimension, Math.round(image.height / 8) * 8));
  const fitsPixels = targetWidth * targetHeight <= LIMITS.maxPixels;
  const w = fitsPixels ? targetWidth : (image.base_width ?? 512);
  const h = fitsPixels ? targetHeight : (image.base_height ?? 512);
  const preset = findPresetForDimensions(w, h);
  return {
    ...reused,
    mode: 'img2img',
    sourceImageId: image.id,
    sourceImageUrl: image.thumbnail_url,
    denoise: LIMITS.defaultImg2ImgDenoise,
    resolutionId: preset ? preset.id : CUSTOM_RESOLUTION_ID,
    customWidth: String(w),
    customHeight: String(h),
    seedMode: 'random',
    seedValue: '',
    hiresFix: false,
    upscaleFactor: 0,
    count: 1,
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
