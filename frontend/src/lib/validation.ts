import type { ProfileLimits } from '../types';
import {
  DEFAULT_PROFILE_LIMITS,
  LIMITS,
  SAMPLER_OPTIONS,
  SCHEDULER_OPTIONS,
} from './constants';
import {
  diffusionExceedsLimit,
  estimateGenerationCost,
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
  count?: string;
  sampling?: string;
  loras?: string;
}

export const MAX_PIXELS_LABEL = new Intl.NumberFormat('pt-BR').format(LIMITS.maxPixels);

function formatMp(pixels: number): string {
  return (pixels / 1_000_000).toLocaleString('pt-BR', { maximumFractionDigits: 2 });
}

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

export function validateForm(
  form: ComposerForm,
  limits: ProfileLimits = DEFAULT_PROFILE_LIMITS,
  modelFamily: string = 'sd15',
): FormErrors {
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
    const plan = planForForm(form, limits);
    if (
      form.hiresFix &&
      width * height >= 512 * 768 &&
      form.hiresScale > limits.max_hires_scale_large_base
    ) {
      errors.size =
        `Com base de ${width} × ${height} px no perfil 6 GB, use Hires de no máximo ` +
        `${limits.max_hires_scale_large_base.toLocaleString('pt-BR')}× (2× apenas em bases até 512 × 512 px).`;
    } else if (diffusionExceedsLimit(plan, limits)) {
      errors.size =
        `Com Hires fix esta resolução passaria dos limites de difusão ` +
        `(${plan.diffusionWidth} × ${plan.diffusionHeight} px; máximo de ` +
        `${limits.max_diffusion_dimension} px por lado e ${formatMp(limits.max_diffusion_pixels)} MP). ` +
        `Reduza a resolução base, o fator de hires ou escolha “Rápida”.`;
    }
  }

  if (form.seedMode === 'fixed' && parseSeedValue(form.seedValue) === null) {
    errors.seed = `Informe uma seed entre ${LIMITS.minSeed} e ${LIMITS.maxSeed}, ou escolha “Aleatória”.`;
  }

  if (
    !Number.isInteger(form.steps) ||
    form.steps < LIMITS.minSteps ||
    form.steps > limits.max_steps
  ) {
    errors.steps = `Os passos base devem estar entre ${LIMITS.minSteps} e ${limits.max_steps} neste perfil.`;
  }

  if (
    !Number.isFinite(form.cfg) ||
    form.cfg < LIMITS.minCfg ||
    form.cfg > limits.max_cfg
  ) {
    errors.cfg = `O CFG deve estar entre ${LIMITS.minCfg} e ${limits.max_cfg} (acima de 12 degrada a imagem).`;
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
    const totalSteps = form.steps + form.hiresSteps;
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
      form.hiresSteps > limits.max_hires_steps
    ) {
      errors.hires = `Os passos do Hires fix devem estar entre ${LIMITS.minSteps} e ${limits.max_hires_steps} neste perfil.`;
    } else if (totalSteps > limits.max_total_steps) {
      errors.hires = `Total combinado de passos (${totalSteps}) excede o limite de ${limits.max_total_steps}. Reduza os passos base ou do Hires.`;
    } else if (
      form.upscaleFactor > 0 &&
      form.hiresScale > 1.5 &&
      !limits.allow_hires_above_1_5_with_upscale
    ) {
      errors.hires =
        'Não combine Hires acima de 1,5× com upscale no perfil 6 GB / 8 GB RAM.';
    }
  }

  if (!(LIMITS.upscaleFactors as readonly number[]).includes(form.upscaleFactor)) {
    errors.hires = 'O fator de upscale deve ser 0, 2 ou 4.';
  }

  if (form.upscaleFactor > 0 && form.count > limits.max_count_upscale) {
    errors.count = `Com upscale ativo no perfil 6 GB, gere no máximo ${limits.max_count_upscale} imagem por vez.`;
  } else if (form.hiresFix && form.count > limits.max_count_hires) {
    errors.count = `Com Hires fix ativo no perfil 6 GB, gere no máximo ${limits.max_count_hires} imagens por vez.`;
  }

  if (modelFamily === 'sdxl' && limits.profile === 'low') {
    if (form.hiresFix) {
      errors.hires =
        'No perfil 6 GB, modelos SDXL já geram em alta resolução nativa (ex.: 1024 × 1024). Desative o Hires fix e use “Aprimorar HD” depois.';
    } else if (form.upscaleFactor > 0) {
      errors.hires =
        'No perfil 6 GB, gere em SDXL sem upscale e clique em “Aprimorar HD (2×)” na imagem pronta.';
    }
    if (form.count > 1) {
      errors.count = 'Com SDXL no perfil 6 GB, gere 1 imagem por vez.';
    }
  }

  if (
    form.mode === 'img2img' &&
    (!Number.isFinite(form.denoise) ||
      form.denoise < LIMITS.minImg2ImgDenoise ||
      form.denoise > LIMITS.maxImg2ImgDenoise)
  ) {
    errors.hires = `O denoise do img2img deve estar entre ${LIMITS.minImg2ImgDenoise} e ${LIMITS.maxImg2ImgDenoise}.`;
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

export function getFormWarnings(
  form: ComposerForm,
  limits: ProfileLimits = DEFAULT_PROFILE_LIMITS,
): string[] {
  const warnings: string[] = [];
  if (form.cfg > limits.warn_cfg && form.cfg <= limits.max_cfg) {
    warnings.push(
      `CFG ${form.cfg.toLocaleString('pt-BR')} é alto: valores acima de ${limits.warn_cfg} tendem a saturar cores. 6 a 8 costuma render melhor.`,
    );
  }
  const totalSteps = form.steps + (form.hiresFix ? form.hiresSteps : 0);
  if (totalSteps > limits.warn_total_steps && totalSteps <= limits.max_total_steps) {
    warnings.push(
      `Total de ${totalSteps} passos (acima de ${limits.warn_total_steps}): aumenta o tempo sem ganho proporcional de detalhe.`,
    );
  }
  if (/transparent\s+background/i.test(form.prompt)) {
    warnings.push(
      'O SD 1.5 não gera transparência real (canal alfa); prefira um fundo simples (ex.: solid white background) e remova o fundo depois.',
    );
  }
  const estimate = estimateGenerationCost(form, limits);
  if (estimate.estimatedSeconds > 120) {
    warnings.push(
      'Configuração pesada para 6 GB VRAM / 8 GB RAM: pode passar de 2 minutos. Para ficar abaixo de 1 minuto, use 512 × 512 com Padrão ou Rápida.',
    );
  }
  return warnings;
}

export function hasErrors(errors: FormErrors): boolean {
  return Object.values(errors).some(Boolean);
}
