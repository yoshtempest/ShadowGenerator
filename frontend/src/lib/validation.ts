import { LIMITS, SAMPLER_OPTIONS, SCHEDULER_OPTIONS } from './constants';
import {
  diffusionExceedsLimit,
  parseSeedValue,
  planForForm,
  resolveDimensions,
  type ComposerForm,
} from './form';

export interface FormErrors {
  prompt?: string;
  negativePrompt?: string;
  size?: string;
  seed?: string;
  steps?: string;
  cfg?: string;
  hires?: string;
  sampling?: string;
  loras?: string;
}

export const MAX_PIXELS_LABEL = new Intl.NumberFormat('pt-BR').format(LIMITS.maxPixels);

export function validateDimensions(width: number, height: number): string | null {
  if (
    !Number.isInteger(width) ||
    width < LIMITS.minDimension ||
    width > LIMITS.maxDimension
  ) {
    return `A largura deve estar entre ${LIMITS.minDimension} e ${LIMITS.maxDimension} pixels.`;
  }
  if (width % LIMITS.dimensionStep !== 0) {
    return `A largura deve ser múltipla de ${LIMITS.dimensionStep} pixels.`;
  }
  if (
    !Number.isInteger(height) ||
    height < LIMITS.minDimension ||
    height > LIMITS.maxDimension
  ) {
    return `A altura deve estar entre ${LIMITS.minDimension} e ${LIMITS.maxDimension} pixels.`;
  }
  if (height % LIMITS.dimensionStep !== 0) {
    return `A altura deve ser múltipla de ${LIMITS.dimensionStep} pixels.`;
  }
  if (width * height > LIMITS.maxPixels) {
    return `A resolução máxima é de ${MAX_PIXELS_LABEL} pixels (1 megapixel). Reduza a largura ou a altura.`;
  }
  return null;
}

const SAMPLERS = new Set(SAMPLER_OPTIONS.map((item) => item.value));
const SCHEDULERS = new Set(SCHEDULER_OPTIONS.map((item) => item.value));

export function validateForm(form: ComposerForm): FormErrors {
  const errors: FormErrors = {};

  const prompt = form.prompt.trim();
  if (!prompt) {
    errors.prompt = 'Descreva a imagem que você quer criar.';
  } else if (prompt.length > LIMITS.maxPromptLength) {
    errors.prompt = `O prompt deve ter no máximo ${LIMITS.maxPromptLength} caracteres.`;
  }

  if (form.negativePrompt.trim().length > LIMITS.maxNegativePromptLength) {
    errors.negativePrompt = `O prompt negativo deve ter no máximo ${LIMITS.maxNegativePromptLength} caracteres.`;
  }

  const { width, height } = resolveDimensions(form);
  const sizeError = validateDimensions(width, height);
  if (sizeError) {
    errors.size = sizeError;
  } else {
    const plan = planForForm(form);
    if (diffusionExceedsLimit(plan)) {
      errors.size =
        `Com Hires fix esta resolução passaria dos limites de difusão ` +
        `(${plan.diffusionWidth} × ${plan.diffusionHeight} px; máximo de ` +
        `${LIMITS.maxDiffusionDimension} px por lado e 1,8 megapixel). ` +
        `Reduza a resolução base, o fator de hires ou escolha “Rápida”.`;
    }
  }

  if (form.seedMode === 'fixed' && parseSeedValue(form.seedValue) === null) {
    errors.seed = `Informe uma seed entre ${LIMITS.minSeed} e ${LIMITS.maxSeed}, ou escolha “Aleatória”.`;
  }

  if (
    !Number.isInteger(form.steps) ||
    form.steps < LIMITS.minSteps ||
    form.steps > LIMITS.maxSteps
  ) {
    errors.steps = `Os passos devem estar entre ${LIMITS.minSteps} e ${LIMITS.maxSteps}.`;
  }

  if (!Number.isFinite(form.cfg) || form.cfg < LIMITS.minCfg || form.cfg > LIMITS.maxCfg) {
    errors.cfg = `O CFG deve estar entre ${LIMITS.minCfg} e ${LIMITS.maxCfg}.`;
  }

  if (!SAMPLERS.has(form.sampler)) {
    errors.sampling = 'Escolha um amostrador suportado.';
  } else if (!SCHEDULERS.has(form.scheduler)) {
    errors.sampling = 'Escolha um agendador suportado.';
  } else if (
    !Number.isInteger(form.clipSkip) ||
    form.clipSkip < LIMITS.minClipSkip ||
    form.clipSkip > LIMITS.maxClipSkip
  ) {
    errors.sampling = `O Clip Skip deve estar entre ${LIMITS.minClipSkip} e ${LIMITS.maxClipSkip}.`;
  }

  if (form.hiresFix) {
    if (
      !Number.isFinite(form.hiresScale) ||
      form.hiresScale < LIMITS.minHiresScale ||
      form.hiresScale > LIMITS.maxHiresScale
    ) {
      errors.hires = `A escala do Hires fix deve estar entre ${LIMITS.minHiresScale} e ${LIMITS.maxHiresScale}.`;
    } else if (
      !Number.isFinite(form.hiresDenoise) ||
      form.hiresDenoise < LIMITS.minHiresDenoise ||
      form.hiresDenoise > LIMITS.maxHiresDenoise
    ) {
      errors.hires = `O denoise do Hires fix deve estar entre ${LIMITS.minHiresDenoise} e ${LIMITS.maxHiresDenoise}.`;
    } else if (
      !Number.isInteger(form.hiresSteps) ||
      form.hiresSteps < LIMITS.minSteps ||
      form.hiresSteps > LIMITS.maxSteps
    ) {
      errors.hires = `Os passos do Hires fix devem estar entre ${LIMITS.minSteps} e ${LIMITS.maxSteps}.`;
    }
  }

  if (!(LIMITS.upscaleFactors as readonly number[]).includes(form.upscaleFactor)) {
    errors.hires = 'O fator de upscale deve ser 0, 2 ou 4.';
  }

  if (form.loras.length > LIMITS.maxLoras) {
    errors.loras = `Use no máximo ${LIMITS.maxLoras} LoRAs por geração.`;
  } else {
    const names = form.loras.map((lora) => lora.name.trim());
    if (names.some((name) => !name)) {
      errors.loras = 'Escolha um arquivo de LoRA válido.';
    } else if (new Set(names).size !== names.length) {
      errors.loras = 'Não repita o mesmo LoRA na mesma geração.';
    } else if (
      form.loras.some(
        (lora) =>
          !Number.isFinite(lora.strengthModel) ||
          lora.strengthModel < 0 ||
          lora.strengthModel > LIMITS.maxLoraStrength ||
          !Number.isFinite(lora.strengthClip) ||
          lora.strengthClip < 0 ||
          lora.strengthClip > LIMITS.maxLoraStrength,
      )
    ) {
      errors.loras = `A força dos LoRAs deve estar entre 0 e ${LIMITS.maxLoraStrength}.`;
    }
  }

  return errors;
}

export function hasErrors(errors: FormErrors): boolean {
  return Object.values(errors).some(Boolean);
}
