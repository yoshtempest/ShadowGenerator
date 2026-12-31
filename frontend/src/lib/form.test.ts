import { describe, expect, it } from 'vitest';
import {
  applyImageAsImg2Img,
  applyImageToForm,
  buildGenerationRequest,
  clampOutputDimensions,
  computeRenderPlan,
  composeBuilderPrompt,
  detectQualityPreset,
  diffusionExceedsLimit,
  estimateClipTokens,
  estimateGenerationCost,
  findPresetForDimensions,
  parseSeedValue,
  planForForm,
  qualityPresetPatch,
  resolveDimensions,
  sanitizeForm,
  DEFAULT_FORM,
  type ComposerForm,
} from './form';
import {
  getFormWarnings,
  validateDimensions,
  validateForm,
  hasErrors,
} from './validation';
import {
  DEFAULT_NEGATIVE_PROMPT,
  LIMITS,
  RESOLUTION_PRESETS,
} from './constants';
import type { ImageOut } from '../types';

function formWith(overrides: Partial<ComposerForm> = {}): ComposerForm {
  return { ...DEFAULT_FORM, prompt: 'medieval warrior in golden armor', ...overrides };
}

function imageWith(overrides: Partial<ImageOut> = {}): ImageOut {
  return {
    id: 'img-1',
    generation_id: 'gen-1',
    position: 0,
    seed: 42,
    width: 768,
    height: 1024,
    base_width: 512,
    base_height: 768,
    file_size: 123456,
    created_at: '2026-03-10T15:30:00Z',
    prompt: 'Retrato de uma exploradora',
    original_prompt: 'Retrato de uma exploradora',
    negative_prompt: 'low quality, blurry',
    original_negative_prompt: 'low quality, blurry',
    model: 'v1-5-pruned-emaonly.safetensors',
    mode: 'txt2img',
    steps: 30,
    cfg: 6.5,
    sampler: 'dpmpp_2m',
    scheduler: 'karras',
    style: 'none',
    clip_skip: 1,
    vae: 'embedded',
    hires_fix: false,
    hires_scale: 1.5,
    hires_denoise: 0.45,
    hires_steps: 15,
    upscale_factor: 0,
    upscaler: null,
    loras: [],
    url: '/api/images/img-1/file',
    thumbnail_url: '/api/images/img-1/thumbnail',
    download_url: '/api/images/img-1/download',
    ...overrides,
  };
}

describe('sanitizeForm', () => {
  it('retorna os padrões para entradas inválidas', () => {
    expect(sanitizeForm(null)).toEqual(DEFAULT_FORM);
    expect(sanitizeForm('texto')).toEqual(DEFAULT_FORM);
    expect(sanitizeForm({})).toEqual(DEFAULT_FORM);
  });

  it('preserva valores válidos, incluindo os novos campos de qualidade', () => {
    const form = sanitizeForm({
      prompt: 'floresta mágica',
      negativePrompt: 'texto',
      model: 'modelo.safetensors',
      style: 'fantasy',
      resolutionId: 'portrait-768',
      customWidth: '640',
      customHeight: '896',
      count: 3,
      seedMode: 'fixed',
      seedValue: '123456',
      steps: 40,
      cfg: 8.5,
      sampler: 'dpmpp_2m_sde',
      scheduler: 'exponential',
      clipSkip: 2,
      vae: 'vae-ft-mse-840000-ema-pruned.safetensors',
      hiresFix: true,
      hiresScale: 1.8,
      hiresDenoise: 0.5,
      hiresSteps: 18,
      hiresMode: 'pixel',
      detailEnhance: 'strong',
      sharpen: false,
      webSearch: false,
      upscaleFactor: 2,
      upscaler: 'RealESRGAN_x4plus.pth',
      loras: [
        { name: 'style.safetensors', strengthModel: 0.7, strengthClip: 0.6 },
      ],
      advancedOpen: true,
    });
    expect(form).toEqual({
      mode: 'txt2img',
      sourceImageId: null,
      sourceImageUrl: null,
      denoise: LIMITS.defaultImg2ImgDenoise,
      prompt: 'floresta mágica',
      negativePrompt: 'texto',
      model: 'modelo.safetensors',
      style: 'fantasy',
      resolutionId: 'portrait-768',
      customWidth: '640',
      customHeight: '896',
      count: 3,
      seedMode: 'fixed',
      seedValue: '123456',
      steps: 40,
      cfg: 8.5,
      sampler: 'dpmpp_2m_sde',
      scheduler: 'exponential',
      clipSkip: 2,
      vae: 'vae-ft-mse-840000-ema-pruned.safetensors',
      hiresFix: true,
      hiresScale: 1.8,
      hiresDenoise: 0.5,
      hiresSteps: 18,
      hiresMode: 'pixel',
      detailEnhance: 'strong',
      sharpen: false,
      webSearch: false,
      upscaleFactor: 2,
      upscaler: 'RealESRGAN_x4plus.pth',
      loras: [{ name: 'style.safetensors', strengthModel: 0.7, strengthClip: 0.6 }],
      advancedOpen: true,
    });
  });

  it('corrige e limita campos fora do intervalo', () => {
    const form = sanitizeForm({
      prompt: 'a'.repeat(2500),
      negativePrompt: 123,
      model: 42,
      style: 'inexistente',
      resolutionId: 'desconhecida',
      customWidth: '12px',
      customHeight: '99999',
      count: 99,
      seedMode: 'talvez',
      seedValue: '12a',
      steps: 0,
      cfg: 99,
      sampler: 'sampler_falso',
      scheduler: 'scheduler_falso',
      clipSkip: 9,
      hiresScale: 99,
      hiresDenoise: 0,
      hiresSteps: 999,
      upscaleFactor: 3,
      loras: [
        { name: 'a.safetensors', strengthModel: 9, strengthClip: -2 },
        { name: 'b.safetensors' },
        { name: 'c.safetensors' },
        { name: 'd.safetensors' },
      ],
      advancedOpen: 'sim',
    });
    expect(form.prompt).toHaveLength(LIMITS.maxPromptLength);
    expect(form.negativePrompt).toBe(DEFAULT_FORM.negativePrompt);
    expect(form.model).toBe('');
    expect(form.style).toBe('none');
    expect(form.resolutionId).toBe(DEFAULT_FORM.resolutionId);
    expect(form.customWidth).toBe(DEFAULT_FORM.customWidth);
    expect(form.customHeight).toBe(DEFAULT_FORM.customHeight);
    expect(form.count).toBe(DEFAULT_FORM.count);
    expect(form.seedMode).toBe('random');
    expect(form.seedValue).toBe('');
    expect(form.steps).toBe(DEFAULT_FORM.steps);
    expect(form.cfg).toBe(LIMITS.maxCfg);
    expect(form.sampler).toBe(LIMITS.defaultSampler);
    expect(form.scheduler).toBe(LIMITS.defaultScheduler);
    expect(form.clipSkip).toBe(LIMITS.defaultClipSkip);
    expect(form.hiresScale).toBe(LIMITS.maxHiresScale);
    expect(form.hiresDenoise).toBe(LIMITS.minHiresDenoise);
    expect(form.hiresSteps).toBe(DEFAULT_FORM.hiresSteps);
    expect(form.upscaleFactor).toBe(0);
    expect(form.loras).toEqual([
      { name: 'a.safetensors', strengthModel: LIMITS.maxLoraStrength, strengthClip: 0 },
      { name: 'b.safetensors', strengthModel: LIMITS.defaultLoraStrength, strengthClip: LIMITS.defaultLoraStrength },
      { name: 'c.safetensors', strengthModel: LIMITS.defaultLoraStrength, strengthClip: LIMITS.defaultLoraStrength },
    ]);
    expect(form.advancedOpen).toBe(false);
  });

  it('migra o negativo vazio de formulários antigos para a sugestão em inglês', () => {
    const legacy = sanitizeForm({
      prompt: 'guerreiro',
      negativePrompt: '',
      resolutionId: 'square-512',
      steps: 25,
      cfg: 7,
    });
    expect(legacy.negativePrompt).toBe(DEFAULT_NEGATIVE_PROMPT);
    expect(legacy.style).toBe('none');
    expect(legacy.hiresFix).toBe(true);
    expect(legacy.vae).toBe('auto');
  });

  it('respeita negativo vazio quando o formulário já é da versão nova', () => {
    const form = sanitizeForm({ negativePrompt: '', hiresFix: false });
    expect(form.negativePrompt).toBe('');
    expect(form.hiresFix).toBe(false);
  });

  it('arredonda CFG para múltiplos de 0,5 e aceita resolução personalizada', () => {
    expect(sanitizeForm({ cfg: 7.3 }).cfg).toBe(7.5);
    expect(sanitizeForm({ cfg: 0.2 }).cfg).toBe(LIMITS.minCfg);
    expect(sanitizeForm({ resolutionId: 'custom' }).resolutionId).toBe('custom');
  });
});

describe('resolução e plano de renderização', () => {
  it('resolve presets e dimensões personalizadas', () => {
    expect(resolveDimensions(formWith({ resolutionId: 'portrait-768' }))).toEqual({
      width: 768,
      height: 1024,
    });
    expect(
      resolveDimensions(
        formWith({ resolutionId: 'custom', customWidth: '640', customHeight: '896' }),
      ),
    ).toEqual({ width: 640, height: 896 });
  });

  it('encontra o preset equivalente para dimensões conhecidas', () => {
    expect(findPresetForDimensions(512, 512)?.id).toBe('square-512');
    expect(findPresetForDimensions(1024, 768)?.id).toBe('landscape-768');
    expect(findPresetForDimensions(640, 896)).toBeUndefined();
  });

  it('todos os presets respeitam os limites do backend', () => {
    for (const preset of RESOLUTION_PRESETS) {
      expect(validateDimensions(preset.width, preset.height)).toBeNull();
    }
  });

  it('calcula hires e upscale com arredondamento para múltiplos de 8', () => {
    expect(
      computeRenderPlan(512, 768, { hiresFix: true, hiresScale: 1.5, upscaleFactor: 0 }),
    ).toEqual({
      baseWidth: 512,
      baseHeight: 768,
      diffusionWidth: 768,
      diffusionHeight: 1152,
      outputWidth: 768,
      outputHeight: 1152,
    });
    const plan = computeRenderPlan(512, 768, {
      hiresFix: true,
      hiresScale: 1.5,
      upscaleFactor: 2,
    });
    expect(plan.outputHeight).toBe(1536);
    expect(plan.outputWidth).toBe(1024);
    // O upscale 2x de 768x1152 é reduzido proporcionalmente para caber no perfil 6 GB (1536 px).
    expect(Math.max(plan.outputWidth, plan.outputHeight)).toBeLessThanOrEqual(
      LIMITS.maxOutputDimension,
    );
    expect(plan.outputWidth * plan.outputHeight).toBeLessThanOrEqual(LIMITS.maxOutputPixels);
    expect(plan.outputWidth % 8).toBe(0);
    expect(plan.outputHeight % 8).toBe(0);
  });

  it('limita saída e detecta excesso de difusão', () => {
    const [width, height] = clampOutputDimensions(3000, 1000);
    expect(width).toBeLessThanOrEqual(LIMITS.maxOutputDimension);
    expect(height).toBeLessThanOrEqual(LIMITS.maxOutputDimension);
    expect(width * height).toBeLessThanOrEqual(LIMITS.maxOutputPixels);
    const huge = planForForm(
      formWith({
        resolutionId: 'square-1024',
        hiresFix: true,
        hiresScale: 2,
      }),
    );
    expect(diffusionExceedsLimit(huge)).toBe(true);
    const standard = planForForm(
      formWith({ resolutionId: 'portrait-512', hiresFix: true, hiresScale: 1.5 }),
    );
    expect(diffusionExceedsLimit(standard)).toBe(false);
  });

  it('detecta e aplica presets de qualidade', () => {
    expect(qualityPresetPatch('fast', true)).toEqual({
      steps: LIMITS.defaultSteps,
      hiresFix: false,
      upscaleFactor: 0,
    });
    expect(qualityPresetPatch('standard', true)).toMatchObject({
      steps: LIMITS.defaultSteps,
      hiresFix: true,
      hiresScale: LIMITS.defaultHiresScale,
      hiresSteps: LIMITS.defaultHiresSteps,
      upscaleFactor: 0,
    });
    expect(qualityPresetPatch('max', true)).toMatchObject({
      steps: LIMITS.defaultSteps,
      hiresFix: true,
      hiresScale: LIMITS.defaultHiresScale,
      hiresSteps: LIMITS.defaultHiresSteps,
      upscaleFactor: 2,
      count: 1,
    });
    expect(qualityPresetPatch('max', false)).toMatchObject({
      hiresFix: true,
      hiresScale: LIMITS.defaultHiresScale,
      upscaleFactor: 0,
      count: 1,
    });
    expect(detectQualityPreset(formWith({ hiresFix: false, upscaleFactor: 0 }))).toBe('fast');
    expect(detectQualityPreset(formWith({ hiresFix: true, upscaleFactor: 0 }))).toBe('standard');
    expect(detectQualityPreset(formWith({ hiresFix: true, upscaleFactor: 2 }))).toBe('max');
    expect(
      detectQualityPreset(formWith({ hiresFix: true, hiresScale: 1.7, upscaleFactor: 0 })),
    ).toBe('custom');
  });

  it('estima tempo e memória e sinaliza risco para 6 GB / 8 GB', () => {
    const fast = estimateGenerationCost(
      formWith({ resolutionId: 'square-512', steps: 20, hiresFix: false, upscaleFactor: 0 }),
    );
    expect(fast.risk).toBe('fast');
    expect(fast.estimatedSeconds).toBeLessThanOrEqual(40);

    const heavy = estimateGenerationCost(
      formWith({
        resolutionId: 'portrait-512',
        steps: 25,
        hiresFix: true,
        hiresScale: 1.5,
        hiresSteps: 15,
        upscaleFactor: 2,
      }),
    );
    expect(heavy.risk).toBe('heavy');
    expect(heavy.estimatedSeconds).toBeGreaterThan(120);
  });
});

describe('prompt', () => {
  it('estima tokens e compõe o construtor sem vírgulas duplicadas', () => {
    expect(estimateClipTokens('')).toBe(0);
    expect(estimateClipTokens('one two three four five')).toBe(7);
    expect(
      composeBuilderPrompt(['warrior', ' holding sword, ', '', 'dramatic lighting']),
    ).toBe('warrior, holding sword, dramatic lighting');
  });
});

describe('parseSeedValue', () => {
  it('aceita inteiros no intervalo permitido', () => {
    expect(parseSeedValue('0')).toBe(0);
    expect(parseSeedValue('42')).toBe(42);
    expect(parseSeedValue(` ${LIMITS.maxSeed} `)).toBe(LIMITS.maxSeed);
  });

  it('rejeita entradas inválidas ou fora do intervalo', () => {
    expect(parseSeedValue('')).toBeNull();
    expect(parseSeedValue('-1')).toBeNull();
    expect(parseSeedValue('12a')).toBeNull();
    expect(parseSeedValue('4294967296')).toBeNull();
    expect(parseSeedValue('00000000001')).toBeNull();
  });
});

describe('buildGenerationRequest', () => {
  it('monta o payload completo com amostragem e pós-processamento', () => {
    const payload = buildGenerationRequest(
      formWith({
        prompt: '  medieval warrior  ',
        negativePrompt: '  blurry, text  ',
        model: '',
        style: 'fantasy',
        resolutionId: 'square-512',
        count: 2,
        seedMode: 'random',
        seedValue: '999',
        steps: 20,
        cfg: 6.5,
        sampler: 'dpmpp_2m_sde',
        scheduler: 'karras',
        clipSkip: 2,
        vae: 'auto',
        hiresFix: true,
        hiresScale: 1.6,
        hiresDenoise: 0.4,
        hiresSteps: 12,
        upscaleFactor: 0,
        upscaler: 'ignorado.pth',
        loras: [{ name: 'style.safetensors', strengthModel: 0.7, strengthClip: 0.5 }],
      }),
    );
    expect(payload).toEqual({
      prompt: 'medieval warrior',
      negative_prompt: 'blurry, text',
      width: 512,
      height: 512,
      count: 2,
      seed: -1,
      steps: 20,
      cfg: 6.5,
      mode: 'txt2img',
      sampler: 'dpmpp_2m_sde',
      scheduler: 'karras',
      clip_skip: 2,
      style: 'fantasy',
      vae: 'auto',
      hires_fix: true,
      hires_scale: 1.6,
      hires_denoise: 0.4,
      hires_steps: 12,
      hires_mode: 'auto',
      detail_enhance: 'subtle',
      sharpen: true,
      web_search: false,
      upscale_factor: 0,
      loras: [{ name: 'style.safetensors', strength_model: 0.7, strength_clip: 0.5 }],
    });
    expect('model' in payload).toBe(false);
    expect('upscaler' in payload).toBe(false);
  });

  it('inclui modelo, seed fixa, upscaler e dimensões personalizadas', () => {
    const payload = buildGenerationRequest(
      formWith({
        model: 'DreamShaper_8_pruned.safetensors',
        seedMode: 'fixed',
        seedValue: '42',
        resolutionId: 'custom',
        customWidth: '640',
        customHeight: '896',
        upscaleFactor: 2,
        upscaler: 'RealESRGAN_x4plus.pth',
      }),
    );
    expect(payload.model).toBe('DreamShaper_8_pruned.safetensors');
    expect(payload.seed).toBe(42);
    expect(payload.width).toBe(640);
    expect(payload.height).toBe(896);
    expect(payload.upscale_factor).toBe(2);
    expect(payload.upscaler).toBe('RealESRGAN_x4plus.pth');
  });

  it('usa seed aleatória quando a seed fixa é inválida', () => {
    expect(
      buildGenerationRequest(formWith({ seedMode: 'fixed', seedValue: 'abc' })).seed,
    ).toBe(-1);
  });

  it('propaga webSearch (Tempest-AI) no sanitizeForm, payload e reutilização', () => {
    const sanitized = sanitizeForm({ prompt: 'Goku of Dragon Ball anime', webSearch: true });
    expect(sanitized.webSearch).toBe(true);
    expect(buildGenerationRequest(sanitized).web_search).toBe(true);

    const reused = applyImageToForm(
      formWith({ webSearch: false }),
      imageWith({
        web_research: {
          query: 'Goku appearance',
          summary: 'Goku: cabelo preto espetado e quimono laranja.',
          enriched_prompt: 'Goku, spiky black hair, orange gi',
          sources: [],
          used_llm: true,
        },
      }),
    );
    expect(reused.webSearch).toBe(true);
  });
});

describe('applyImageToForm', () => {
  it('reaproveita todos os parâmetros relevantes da imagem', () => {
    const base = formWith({ model: 'outro.safetensors', resolutionId: 'square-512' });
    const next = applyImageToForm(
      base,
      imageWith({
        style: 'fantasy',
        sampler: 'dpmpp_2m_sde',
        scheduler: 'exponential',
        clip_skip: 2,
        vae: 'vae-ft-mse-840000-ema-pruned.safetensors',
        hires_fix: true,
        hires_scale: 1.8,
        hires_denoise: 0.5,
        hires_steps: 18,
        upscale_factor: 2,
        upscaler: 'RealESRGAN_x4plus.pth',
        loras: [{ name: 'style.safetensors', strength_model: 0.7, strength_clip: 0.6 }],
      }),
    );
    expect(next.prompt).toBe('Retrato de uma exploradora');
    expect(next.negativePrompt).toBe('low quality, blurry');
    expect(next.model).toBe('v1-5-pruned-emaonly.safetensors');
    expect(next.style).toBe('fantasy');
    expect(next.resolutionId).toBe('portrait-512');
    expect(next.customWidth).toBe('512');
    expect(next.customHeight).toBe('768');
    expect(next.count).toBe(1);
    expect(next.seedMode).toBe('fixed');
    expect(next.seedValue).toBe('42');
    expect(next.steps).toBe(30);
    expect(next.cfg).toBe(6.5);
    expect(next.sampler).toBe('dpmpp_2m_sde');
    expect(next.scheduler).toBe('exponential');
    expect(next.clipSkip).toBe(2);
    expect(next.vae).toBe('vae-ft-mse-840000-ema-pruned.safetensors');
    expect(next.hiresFix).toBe(true);
    expect(next.hiresScale).toBe(1.8);
    expect(next.hiresDenoise).toBe(0.5);
    expect(next.hiresSteps).toBe(18);
    expect(next.upscaleFactor).toBe(2);
    expect(next.upscaler).toBe('RealESRGAN_x4plus.pth');
    expect(next.loras).toEqual([
      { name: 'style.safetensors', strengthModel: 0.7, strengthClip: 0.6 },
    ]);
    expect(next.advancedOpen).toBe(true);
  });

  it('seleciona resolução personalizada quando não há preset equivalente', () => {
    const next = applyImageToForm(
      formWith(),
      imageWith({ base_width: 640, base_height: 896, width: 640, height: 896 }),
    );
    expect(next.resolutionId).toBe('custom');
    expect(next.customWidth).toBe('640');
    expect(next.customHeight).toBe('896');
  });

  it('cai em valores padrão para metadados antigos ausentes', () => {
    const legacy = {
      ...imageWith(),
      base_width: undefined,
      base_height: undefined,
      style: undefined,
      clip_skip: undefined,
      vae: undefined,
      loras: undefined,
      upscale_factor: undefined,
      upscaler: undefined,
      hires_fix: undefined,
    } as unknown as ImageOut;
    const next = applyImageToForm(formWith(), legacy);
    expect(next.clipSkip).toBe(1);
    expect(next.vae).toBe('embedded');
    expect(next.hiresFix).toBe(false);
    expect(next.upscaleFactor).toBe(0);
    expect(next.loras).toEqual([]);
  });
});

describe('validateDimensions', () => {
  it('aceita dimensões válidas dentro de 1 megapixel', () => {
    expect(validateDimensions(512, 512)).toBeNull();
    expect(validateDimensions(1024, 1024)).toBeNull();
    expect(validateDimensions(256, 1536)).toBeNull();
  });

  it('rejeita dimensões fora do intervalo', () => {
    expect(validateDimensions(248, 512)).toMatch(/largura/);
    expect(validateDimensions(512, 1544)).toMatch(/altura/);
    expect(validateDimensions(Number.NaN, 512)).toMatch(/largura/);
  });

  it('exige múltiplos de 8', () => {
    expect(validateDimensions(513, 512)).toMatch(/múltipla de 8/);
    expect(validateDimensions(512, 516)).toMatch(/múltipla de 8/);
  });

  it('respeita o limite de pixels', () => {
    expect(validateDimensions(1024, 1032)).toMatch(/1\.048\.576/);
    expect(validateDimensions(1536, 1536)).toMatch(/resolução máxima/);
  });
});

describe('validateForm', () => {
  it('considera um formulário padrão preenchido válido', () => {
    const errors = validateForm(formWith());
    expect(errors).toEqual({});
    expect(hasErrors(errors)).toBe(false);
  });

  it('exige prompt não vazio', () => {
    expect(validateForm(formWith({ prompt: '   ' })).prompt).toBeDefined();
    expect(hasErrors(validateForm(formWith({ prompt: '' })))).toBe(true);
  });

  it('valida prompt negativo, tamanho e seed fixa', () => {
    const errors = validateForm(
      formWith({
        negativePrompt: 'x'.repeat(LIMITS.maxNegativePromptLength + 1),
        resolutionId: 'custom',
        customWidth: '1032',
        customHeight: '1024',
        seedMode: 'fixed',
        seedValue: '',
      }),
    );
    expect(errors.negativePrompt).toBeDefined();
    expect(errors.size).toMatch(/resolução máxima/);
    expect(errors.seed).toBeDefined();
  });

  it('não valida seed no modo aleatório', () => {
    expect(validateForm(formWith({ seedMode: 'random', seedValue: '' })).seed).toBeUndefined();
  });

  it('valida passos, CFG e amostragem', () => {
    expect(validateForm(formWith({ steps: LIMITS.maxSteps + 1 })).steps).toBeDefined();
    expect(validateForm(formWith({ steps: 0 })).steps).toBeDefined();
    expect(validateForm(formWith({ cfg: 0.5 })).cfg).toBeDefined();
    expect(validateForm(formWith({ cfg: 21 })).cfg).toBeDefined();
    expect(validateForm(formWith({ cfg: 7.5 })).cfg).toBeUndefined();
    expect(validateForm(formWith({ sampler: 'invalido' })).sampling).toBeDefined();
    expect(validateForm(formWith({ scheduler: 'invalido' })).sampling).toBeDefined();
    expect(validateForm(formWith({ clipSkip: 9 })).sampling).toBeDefined();
  });

  it('bloqueia hires acima do limite de difusão e valida parâmetros do refino', () => {
    const tooBig = validateForm(
      formWith({ resolutionId: 'square-1024', hiresFix: true, hiresScale: 2 }),
    );
    expect(tooBig.size).toMatch(/Hires/);
    expect(
      validateForm(formWith({ resolutionId: 'portrait-512', hiresFix: true, hiresScale: 2 })).size,
    ).toMatch(/1,5/);
    expect(
      validateForm(
        formWith({ resolutionId: 'square-512', hiresFix: true, hiresScale: 2, upscaleFactor: 2 }),
      ).hires,
    ).toMatch(/Não combine Hires/);
    expect(validateForm(formWith({ hiresFix: true, count: 3 })).count).toBeDefined();
    expect(validateForm(formWith({ hiresFix: false, upscaleFactor: 2, count: 2 })).count).toBeDefined();
    expect(validateForm(formWith({ hiresScale: 3 })).hires).toBeDefined();
    expect(validateForm(formWith({ hiresDenoise: 0.1 })).hires).toBeDefined();
    expect(validateForm(formWith({ hiresSteps: LIMITS.maxHiresSteps + 1 })).hires).toBeDefined();
    expect(validateForm(formWith({ upscaleFactor: 3 })).hires).toBeDefined();
  });

  it('emite avisos não bloqueantes para CFG alto, muitos passos e fundo transparente', () => {
    const warnings = getFormWarnings(
      formWith({
        prompt: 'anime girl, completely transparent background',
        cfg: 10.5,
        steps: 34,
        hiresFix: true,
        hiresSteps: 14,
      }),
    );
    expect(warnings.some((item) => item.includes('CFG'))).toBe(true);
    expect(warnings.some((item) => item.includes('45'))).toBe(true);
    expect(warnings.some((item) => item.includes('transparência'))).toBe(true);
  });

  it('converte imagem para modo img2img com denoise padrão', () => {
    const next = applyImageAsImg2Img(formWith(), imageWith({ id: 'img-99', width: 768, height: 768 }));
    expect(next.mode).toBe('img2img');
    expect(next.sourceImageId).toBe('img-99');
    expect(next.hiresFix).toBe(false);
    expect(next.denoise).toBe(LIMITS.defaultImg2ImgDenoise);
    const payload = buildGenerationRequest(next);
    expect(payload.mode).toBe('img2img');
    expect(payload.source_image_id).toBe('img-99');
    expect(payload.denoise).toBe(LIMITS.defaultImg2ImgDenoise);
  });

  it('bloqueia Hires/upscale em SDXL no perfil conservador', () => {
    const sdxlWithHires = validateForm(
      formWith({ resolutionId: 'square-1024', hiresFix: true }),
      undefined,
      'sdxl',
    );
    expect(sdxlWithHires.hires).toMatch(/SDXL/);
    const sdxlClean = validateForm(
      formWith({ resolutionId: 'square-1024', hiresFix: false, upscaleFactor: 0, steps: 6, cfg: 2 }),
      undefined,
      'sdxl',
    );
    expect(hasErrors(sdxlClean)).toBe(false);
  });

  it('valida LoRAs duplicados, vazios e força fora do intervalo', () => {
    expect(
      validateForm(
        formWith({
          loras: [
            { name: 'a.safetensors', strengthModel: 0.8, strengthClip: 0.8 },
            { name: 'a.safetensors', strengthModel: 0.8, strengthClip: 0.8 },
          ],
        }),
      ).loras,
    ).toBeDefined();
    expect(
      validateForm(
        formWith({
          loras: [{ name: 'a.safetensors', strengthModel: 9, strengthClip: 0.8 }],
        }),
      ).loras,
    ).toBeDefined();
    expect(
      validateForm(
        formWith({
          loras: [
            { name: 'a', strengthModel: 0.8, strengthClip: 0.8 },
            { name: 'b', strengthModel: 0.8, strengthClip: 0.8 },
            { name: 'c', strengthModel: 0.8, strengthClip: 0.8 },
            { name: 'd', strengthModel: 0.8, strengthClip: 0.8 },
          ],
        }),
      ).loras,
    ).toBeDefined();
  });
});
