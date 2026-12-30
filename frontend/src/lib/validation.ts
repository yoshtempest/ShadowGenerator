import { LIMITS } from './constants';
import { parseSeedValue, resolveDimensions, type ComposerForm } from './form';

export interface FormErrors {
  prompt?: string;
  negativePrompt?: string;
  size?: string;
  seed?: string;
  steps?: string;
  cfg?: string;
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
  if (sizeError) errors.size = sizeError;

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

  return errors;
}

export function hasErrors(errors: FormErrors): boolean {
  return Object.values(errors).some(Boolean);
}
