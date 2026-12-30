import { describe, expect, it } from 'vitest';
import {
  applyImageToForm,
  buildGenerationRequest,
  findPresetForDimensions,
  parseSeedValue,
  resolveDimensions,
  sanitizeForm,
  DEFAULT_FORM,
  type ComposerForm,
} from './form';
import { validateDimensions, validateForm, hasErrors } from './validation';
import { LIMITS, RESOLUTION_PRESETS } from './constants';
import type { ImageOut } from '../types';

function formWith(overrides: Partial<ComposerForm> = {}): ComposerForm {
  return { ...DEFAULT_FORM, prompt: 'Um guerreiro medieval', ...overrides };
}

function imageWith(overrides: Partial<ImageOut> = {}): ImageOut {
  return {
    id: 'img-1',
    generation_id: 'gen-1',
    position: 0,
    seed: 42,
    width: 768,
    height: 1024,
    file_size: 123456,
    created_at: '2026-03-10T15:30:00Z',
    prompt: 'Retrato de uma exploradora',
    negative_prompt: 'borrado, texto',
    model: 'v1-5-pruned-emaonly.safetensors',
    mode: 'txt2img',
    steps: 30,
    cfg: 6.5,
    sampler: 'dpmpp_2m',
    scheduler: 'karras',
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

  it('preserva valores válidos', () => {
    const form = sanitizeForm({
      prompt: 'floresta mágica',
      negativePrompt: 'texto',
      model: 'modelo.safetensors',
      resolutionId: 'portrait-768',
      customWidth: '640',
      customHeight: '896',
      count: 3,
      seedMode: 'fixed',
      seedValue: '123456',
      steps: 40,
      cfg: 8.5,
      advancedOpen: true,
    });
    expect(form).toEqual({
      prompt: 'floresta mágica',
      negativePrompt: 'texto',
      model: 'modelo.safetensors',
      resolutionId: 'portrait-768',
      customWidth: '640',
      customHeight: '896',
      count: 3,
      seedMode: 'fixed',
      seedValue: '123456',
      steps: 40,
      cfg: 8.5,
      advancedOpen: true,
    });
  });

  it('corrige e limita campos fora do intervalo', () => {
    const form = sanitizeForm({
      prompt: 'a'.repeat(2500),
      negativePrompt: 123,
      model: 42,
      resolutionId: 'desconhecida',
      customWidth: '12px',
      customHeight: '99999',
      count: 99,
      seedMode: 'talvez',
      seedValue: '12a',
      steps: 0,
      cfg: 99,
      advancedOpen: 'sim',
    });
    expect(form.prompt).toHaveLength(LIMITS.maxPromptLength);
    expect(form.negativePrompt).toBe('');
    expect(form.model).toBe('');
    expect(form.resolutionId).toBe(DEFAULT_FORM.resolutionId);
    expect(form.customWidth).toBe(DEFAULT_FORM.customWidth);
    expect(form.customHeight).toBe(DEFAULT_FORM.customHeight);
    expect(form.count).toBe(DEFAULT_FORM.count);
    expect(form.seedMode).toBe('random');
    expect(form.seedValue).toBe('');
    expect(form.steps).toBe(DEFAULT_FORM.steps);
    expect(form.cfg).toBe(LIMITS.maxCfg);
    expect(form.advancedOpen).toBe(false);
  });

  it('arredonda CFG para múltiplos de 0,5 e aceita resolução personalizada', () => {
    expect(sanitizeForm({ cfg: 7.3 }).cfg).toBe(7.5);
    expect(sanitizeForm({ cfg: 0.2 }).cfg).toBe(LIMITS.minCfg);
    expect(sanitizeForm({ resolutionId: 'custom' }).resolutionId).toBe('custom');
  });
});

describe('resolução', () => {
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
  it('monta o payload com seed aleatória e campos normalizados', () => {
    const payload = buildGenerationRequest(
      formWith({
        prompt: '  guerreiro dourado  ',
        negativePrompt: '  borrado, texto  ',
        resolutionId: 'square-512',
        count: 2,
        seedMode: 'random',
        seedValue: '999',
        steps: 20,
        cfg: 6.5,
        model: '',
      }),
    );
    expect(payload).toEqual({
      prompt: 'guerreiro dourado',
      negative_prompt: 'borrado, texto',
      width: 512,
      height: 512,
      count: 2,
      seed: -1,
      steps: 20,
      cfg: 6.5,
      mode: 'txt2img',
    });
    expect('model' in payload).toBe(false);
  });

  it('inclui modelo e seed fixa quando informados', () => {
    const payload = buildGenerationRequest(
      formWith({
        model: 'v1-5-pruned-emaonly.safetensors',
        seedMode: 'fixed',
        seedValue: '42',
        resolutionId: 'custom',
        customWidth: '640',
        customHeight: '896',
      }),
    );
    expect(payload.model).toBe('v1-5-pruned-emaonly.safetensors');
    expect(payload.seed).toBe(42);
    expect(payload.width).toBe(640);
    expect(payload.height).toBe(896);
  });

  it('usa seed aleatória quando a seed fixa é inválida', () => {
    expect(
      buildGenerationRequest(formWith({ seedMode: 'fixed', seedValue: 'abc' })).seed,
    ).toBe(-1);
  });
});

describe('applyImageToForm', () => {
  it('reaproveita todos os parâmetros relevantes da imagem', () => {
    const base = formWith({ model: 'outro.safetensors', resolutionId: 'square-512' });
    const next = applyImageToForm(base, imageWith());
    expect(next.prompt).toBe('Retrato de uma exploradora');
    expect(next.negativePrompt).toBe('borrado, texto');
    expect(next.model).toBe('v1-5-pruned-emaonly.safetensors');
    expect(next.resolutionId).toBe('portrait-768');
    expect(next.customWidth).toBe('768');
    expect(next.customHeight).toBe('1024');
    expect(next.count).toBe(1);
    expect(next.seedMode).toBe('fixed');
    expect(next.seedValue).toBe('42');
    expect(next.steps).toBe(30);
    expect(next.cfg).toBe(6.5);
    expect(next.advancedOpen).toBe(true);
  });

  it('seleciona resolução personalizada quando não há preset equivalente', () => {
    const next = applyImageToForm(
      formWith(),
      imageWith({ width: 640, height: 896 }),
    );
    expect(next.resolutionId).toBe('custom');
    expect(next.customWidth).toBe('640');
    expect(next.customHeight).toBe('896');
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

  it('valida passos e CFG', () => {
    expect(
      validateForm(formWith({ steps: LIMITS.maxSteps + 1 })).steps,
    ).toBeDefined();
    expect(validateForm(formWith({ steps: 0 })).steps).toBeDefined();
    expect(validateForm(formWith({ cfg: 0.5 })).cfg).toBeDefined();
    expect(validateForm(formWith({ cfg: 21 })).cfg).toBeDefined();
    expect(validateForm(formWith({ cfg: 7.5 })).cfg).toBeUndefined();
  });
});
