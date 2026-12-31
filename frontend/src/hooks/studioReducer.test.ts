import { describe, expect, it } from 'vitest';
import type {
  EngineStatus,
  GenerationOut,
  HealthResponse,
  ImageOut,
  ModelListOut,
  StudioEvent,
} from '../types';
import {
  actionForEvent,
  initialStudioState,
  pickActiveJob,
  studioReducer,
  type StudioAction,
  type StudioState,
} from './studioReducer';

function makeImage(id: string, overrides: Partial<ImageOut> = {}): ImageOut {
  return {
    id,
    generation_id: 'gen-1',
    position: 0,
    seed: 42,
    width: 512,
    height: 512,
    base_width: 512,
    base_height: 512,
    file_size: 1000,
    created_at: '2026-03-10T15:30:00Z',
    prompt: 'guerreiro medieval',
    original_prompt: 'guerreiro medieval',
    negative_prompt: '',
    original_negative_prompt: '',
    model: 'v1-5-pruned-emaonly.safetensors',
    mode: 'txt2img',
    steps: 20,
    cfg: 7,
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
    url: `/api/images/${id}/file`,
    thumbnail_url: `/api/images/${id}/thumbnail`,
    download_url: `/api/images/${id}/download`,
    ...overrides,
  };
}

function makeGeneration(
  id: string,
  overrides: Partial<GenerationOut> = {},
): GenerationOut {
  return {
    id,
    status: 'queued',
    mode: 'txt2img',
    prompt: 'guerreiro medieval',
    original_prompt: 'guerreiro medieval',
    negative_prompt: '',
    original_negative_prompt: '',
    model: 'v1-5-pruned-emaonly.safetensors',
    width: 512,
    height: 512,
    output_width: 512,
    output_height: 512,
    count: 1,
    seed: 42,
    steps: 20,
    cfg: 7,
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
    progress: 0,
    current_step: 0,
    total_steps: 20,
    current_image: 0,
    queue_position: 1,
    error: null,
    created_at: '2026-03-10T15:30:00Z',
    started_at: null,
    completed_at: null,
    images: [],
    ...overrides,
  };
}

function engine(online: boolean): EngineStatus {
  return {
    online,
    url: 'http://127.0.0.1:8188',
    version: '0.50.0',
    device_name: 'cuda:0 NVIDIA GeForce GTX 1660 SUPER : cudaMallocAsync',
    vram_total_mb: 6144,
    vram_free_mb: 5000,
    error: online ? null : 'Conexão recusada',
    checked_at: '2026-03-10T15:30:00Z',
  };
}

function apply(state: StudioState, ...actions: StudioAction[]): StudioState {
  return actions.reduce(studioReducer, state);
}

function stateWith(overrides: Partial<StudioState>): StudioState {
  return { ...initialStudioState, ...overrides };
}

describe('pickActiveJob', () => {
  it('prioriza a geração em execução e depois a primeira da fila', () => {
    const queuedA = makeGeneration('a');
    const running = makeGeneration('b', { status: 'running' });
    const queuedC = makeGeneration('c');
    const completed = makeGeneration('d', { status: 'completed' });
    expect(pickActiveJob([completed, queuedA, running, queuedC])?.id).toBe('b');
    expect(pickActiveJob([completed, queuedA, queuedC])?.id).toBe('a');
    expect(pickActiveJob([completed])).toBeNull();
  });
});

describe('carregamentos REST', () => {
  const health: HealthResponse = {
    status: 'ok',
    name: 'ShadowGenerator',
    version: '0.1.0',
    engine: engine(true),
    queue: { queued: 1, running: 0 },
  };

  it('health/loaded atualiza motor e fila', () => {
    const state = apply(initialStudioState, { type: 'health/loaded', health });
    expect(state.engine?.online).toBe(true);
    expect(state.queue).toEqual({ queued: 1, running: 0 });
  });

  it('models/loaded guarda catálogo e marca como carregado', () => {
    const data: ModelListOut = {
      models: [
        {
          name: 'v1-5-pruned-emaonly.safetensors',
          display_name: 'v1 5 pruned emaonly',
          family: 'sd15',
          supported: true,
          reason: null,
          size_bytes: 4265146304,
          is_default: true,
        },
      ],
      default_model: 'v1-5-pruned-emaonly.safetensors',
      models_dir: '/modelos',
      supported_families: ['sd15'],
      vaes: [],
      upscalers: [],
      loras: [],
      default_vae: null,
      default_upscaler: null,
      styles: [],
    };
    const state = apply(initialStudioState, { type: 'models/loaded', data });
    expect(state.modelsLoaded).toBe(true);
    expect(state.models).toHaveLength(1);
    expect(state.defaultModel).toBe('v1-5-pruned-emaonly.safetensors');
    expect(state.modelsDir).toBe('/modelos');
    expect(state.supportedFamilies).toEqual(['sd15']);
    expect(state.vaes).toEqual([]);
    expect(state.defaultVae).toBeNull();
  });

  it('images/loaded seleciona a primeira imagem quando não há job ativo', () => {
    const first = makeImage('img-1');
    const second = makeImage('img-2');
    const state = apply(initialStudioState, {
      type: 'images/loaded',
      items: [first, second],
      total: 2,
    });
    expect(state.imagesLoaded).toBe(true);
    expect(state.imagesTotal).toBe(2);
    expect(state.selectedImage?.id).toBe('img-1');
  });

  it('images/loaded não rouba a seleção quando há geração ativa', () => {
    const active = makeGeneration('gen-1', { status: 'running' });
    const state = apply(stateWith({ activeJob: active }), {
      type: 'images/loaded',
      items: [makeImage('img-1')],
      total: 1,
    });
    expect(state.selectedImage).toBeNull();
  });

  it('images/loaded mantém a seleção existente e troca quando ela some', () => {
    const first = makeImage('img-1');
    const second = makeImage('img-2');
    const base = stateWith({ images: [first, second], selectedImage: second });
    const kept = apply(base, {
      type: 'images/loaded',
      items: [first, second],
      total: 2,
    });
    expect(kept.selectedImage?.id).toBe('img-2');

    const replaced = apply(kept, {
      type: 'images/loaded',
      items: [first],
      total: 1,
    });
    expect(replaced.selectedImage?.id).toBe('img-1');

    const emptied = apply(replaced, { type: 'images/loaded', items: [], total: 0 });
    expect(emptied.selectedImage).toBeNull();
  });

  it('images/loaded remove duplicatas e reconcilia o lightbox', () => {
    const first = makeImage('img-1');
    const second = makeImage('img-2');
    const base = stateWith({
      images: [first, second],
      lightboxImage: second,
      selectedImage: first,
    });
    const state = apply(base, {
      type: 'images/loaded',
      items: [first, first],
      total: 2,
    });
    expect(state.images).toHaveLength(1);
    expect(state.lightboxImage?.id).toBe('img-1');
  });

  it('images/appended adiciona apenas itens novos', () => {
    const first = makeImage('img-1');
    const second = makeImage('img-2');
    const base = stateWith({ images: [first], imagesTotal: 1, imagesLoaded: true });
    const state = apply(base, {
      type: 'images/appended',
      items: [first, second],
      total: 2,
    });
    expect(state.images.map((image) => image.id)).toEqual(['img-1', 'img-2']);
    expect(state.imagesTotal).toBe(2);
  });

  it('generations/loaded assume o job ativo e não perde um job já acompanhado', () => {
    const queued = makeGeneration('gen-1');
    const running = makeGeneration('gen-2', { status: 'running' });
    const loaded = apply(initialStudioState, {
      type: 'generations/loaded',
      items: [queued, running],
      total: 2,
    });
    expect(loaded.generationsLoaded).toBe(true);
    expect(loaded.generationsTotal).toBe(2);
    expect(loaded.activeJob?.id).toBe('gen-2');

    const tracked = makeGeneration('gen-3', { status: 'running' });
    const kept = apply(stateWith({ activeJob: tracked }), {
      type: 'generations/loaded',
      items: [running],
      total: 1,
    });
    expect(kept.activeJob?.id).toBe('gen-3');
  });

  it('generations/appended adiciona apenas gerações novas', () => {
    const first = makeGeneration('gen-1', { status: 'completed' });
    const second = makeGeneration('gen-2', { status: 'completed' });
    const base = stateWith({
      generations: [first],
      generationsTotal: 1,
      generationsLoaded: true,
    });
    const state = apply(base, {
      type: 'generations/appended',
      items: [first, second],
      total: 2,
    });
    expect(state.generations.map((generation) => generation.id)).toEqual(['gen-1', 'gen-2']);
    expect(state.generationsTotal).toBe(2);
  });
});

describe('eventos de geração e imagem', () => {
  it('generation/upsert adiciona novas gerações no topo e atualiza as existentes', () => {
    const first = makeGeneration('gen-1');
    const second = makeGeneration('gen-2');
    const added = apply(initialStudioState, {
      type: 'generation/upsert',
      generation: first,
    });
    expect(added.generations.map((item) => item.id)).toEqual(['gen-1']);
    expect(added.generationsTotal).toBe(1);
    expect(added.activeJob?.id).toBe('gen-1');

    const addedSecond = apply(added, { type: 'generation/upsert', generation: second });
    expect(addedSecond.generations.map((item) => item.id)).toEqual(['gen-2', 'gen-1']);
    expect(addedSecond.generationsTotal).toBe(2);

    const updated = apply(addedSecond, {
      type: 'generation/upsert',
      generation: { ...first, status: 'running', progress: 25 },
    });
    expect(updated.generations).toHaveLength(2);
    expect(updated.generationsTotal).toBe(2);
    expect(updated.generations.find((item) => item.id === 'gen-1')?.status).toBe('running');
    expect(updated.activeJob?.id).toBe('gen-1');
  });

  it('conclusão seleciona a primeira imagem e libera o próximo job da fila', () => {
    const running = makeGeneration('gen-1', { status: 'running' });
    const queued = makeGeneration('gen-2');
    const image = makeImage('img-1');
    const base = stateWith({
      generations: [running, queued],
      generationsTotal: 2,
      activeJob: running,
    });
    const completed = { ...running, status: 'completed' as const, progress: 100, images: [image] };
    const state = apply(base, { type: 'generation/upsert', generation: completed });
    expect(state.selectedImage?.id).toBe('img-1');
    expect(state.activeJob?.id).toBe('gen-2');
    expect(state.generations.find((item) => item.id === 'gen-1')?.images).toHaveLength(1);
  });

  it('falha ou cancelamento liberam o job ativo sem trocar a imagem selecionada', () => {
    const running = makeGeneration('gen-1', { status: 'running' });
    const selected = makeImage('img-old');
    const base = stateWith({
      generations: [running],
      generationsTotal: 1,
      activeJob: running,
      selectedImage: selected,
    });
    const failed = apply(base, {
      type: 'generation/upsert',
      generation: { ...running, status: 'failed', error: 'Sem VRAM' },
    });
    expect(failed.activeJob).toBeNull();
    expect(failed.selectedImage?.id).toBe('img-old');

    const cancelled = apply(base, {
      type: 'generation/upsert',
      generation: { ...running, status: 'cancelled' },
    });
    expect(cancelled.activeJob).toBeNull();
    expect(cancelled.selectedImage?.id).toBe('img-old');
  });

  it('resposta atrasada com status ativo não reativa um job já cancelado', () => {
    const running = makeGeneration('gen-1', { status: 'running' });
    const base = stateWith({
      generations: [running],
      generationsTotal: 1,
      activeJob: running,
    });
    const cancelled = { ...running, status: 'cancelled' as const, progress: 1.7 };
    const stale = { ...running, status: 'running' as const, progress: 1.7 };
    const state = apply(
      base,
      { type: 'generation/upsert', generation: cancelled },
      { type: 'generation/upsert', generation: stale },
    );
    expect(state.activeJob).toBeNull();
    expect(state.generations[0]?.status).toBe('cancelled');
    expect(state.generations[0]?.progress).toBe(1.7);
  });

  it('progresso atrasado depois de um estado terminal é ignorado', () => {
    const running = makeGeneration('gen-1', { status: 'running' });
    const base = stateWith({
      generations: [running],
      generationsTotal: 1,
      activeJob: running,
    });
    const cancelled = { ...running, status: 'cancelled' as const, progress: 1.7 };
    const state = apply(
      base,
      { type: 'generation/upsert', generation: cancelled },
      {
        type: 'generation/progress',
        data: {
          id: 'gen-1',
          status: 'running',
          progress: 1.7,
          current_step: 1,
          current_image: 0,
          total_steps: 60,
        },
      },
    );
    expect(state.activeJob).toBeNull();
    expect(state.generations[0]?.status).toBe('cancelled');
  });

  it('generation/progress atualiza a geração e o job ativo', () => {
    const running = makeGeneration('gen-1', { status: 'running' });
    const base = stateWith({
      generations: [running],
      generationsTotal: 1,
      activeJob: running,
    });
    const state = apply(base, {
      type: 'generation/progress',
      data: {
        id: 'gen-1',
        status: 'running',
        progress: 35,
        current_step: 7,
        current_image: 0,
        total_steps: 20,
      },
    });
    expect(state.activeJob?.progress).toBe(35);
    expect(state.generations[0]?.current_step).toBe(7);
  });

  it('generation/progress adota o job quando nenhum está ativo', () => {
    const running = makeGeneration('gen-1', { status: 'running' });
    const base = stateWith({ generations: [running], generationsTotal: 1 });
    const state = apply(base, {
      type: 'generation/progress',
      data: {
        id: 'gen-1',
        status: 'running',
        progress: 10,
        current_step: 2,
        current_image: 0,
        total_steps: 20,
      },
    });
    expect(state.activeJob?.id).toBe('gen-1');
    expect(state.activeJob?.progress).toBe(10);
  });

  it('generation.stage atualiza estágio e mantém progresso limitado a 99% enquanto running', () => {
    const running = makeGeneration('gen-1', { status: 'running', progress: 50 });
    const base = stateWith({ generations: [running], generationsTotal: 1, activeJob: running });
    const action = actionForEvent({
      type: 'generation.stage',
      data: {
        id: 'gen-1',
        status: 'running',
        stage: 'vae',
        stage_label: 'Decodificando VAE',
        progress: 100,
        current_step: 20,
        current_image: 0,
        total_steps: 20,
      },
    });
    expect(action).not.toBeNull();
    const state = apply(base, action!);
    expect(state.activeJob?.stage).toBe('vae');
    expect(state.activeJob?.stage_label).toBe('Decodificando VAE');
    expect(state.activeJob?.progress).toBe(99);
  });

  it('image/created insere no topo sem duplicar e só seleciona sem job ativo', () => {
    const first = makeImage('img-1');
    const second = makeImage('img-2');
    const base = stateWith({ images: [first], imagesTotal: 1, imagesLoaded: true });

    const active = makeGeneration('gen-1', { status: 'running' });
    const withActive = apply(stateWith({ ...base, activeJob: active }), {
      type: 'image/created',
      image: second,
    });
    expect(withActive.images.map((image) => image.id)).toEqual(['img-2', 'img-1']);
    expect(withActive.imagesTotal).toBe(2);
    expect(withActive.selectedImage).toBeNull();

    const idle = apply(base, { type: 'image/created', image: second });
    expect(idle.selectedImage?.id).toBe('img-2');

    const duplicate = apply(base, { type: 'image/created', image: first });
    expect(duplicate.images).toHaveLength(1);
    expect(duplicate.imagesTotal).toBe(1);
  });

  it('image/removed atualiza galeria, geração, seleção e lightbox', () => {
    const first = makeImage('img-1');
    const second = makeImage('img-2');
    const generation = makeGeneration('gen-1', {
      status: 'completed',
      images: [first, second],
    });
    const base = stateWith({
      images: [first, second],
      imagesTotal: 2,
      generations: [generation],
      generationsTotal: 1,
      selectedImage: second,
      lightboxImage: second,
    });
    const state = apply(base, {
      type: 'image/removed',
      id: 'img-2',
      generationId: 'gen-1',
    });
    expect(state.images.map((image) => image.id)).toEqual(['img-1']);
    expect(state.imagesTotal).toBe(1);
    expect(state.generations[0]?.images.map((image) => image.id)).toEqual(['img-1']);
    expect(state.selectedImage?.id).toBe('img-1');
    expect(state.lightboxImage?.id).toBe('img-1');
  });

  it('image/removed seguido de generation/removed não desconta duas vezes o total', () => {
    const only = makeImage('img-1');
    const generation = makeGeneration('gen-1', { status: 'completed', images: [only] });
    const base = stateWith({
      images: [only],
      imagesTotal: 1,
      generations: [generation],
      generationsTotal: 1,
      selectedImage: only,
    });
    const state = apply(
      base,
      { type: 'image/removed', id: 'img-1', generationId: 'gen-1' },
      { type: 'generation/removed', id: 'gen-1', imageIds: ['img-1'] },
    );
    expect(state.images).toEqual([]);
    expect(state.imagesTotal).toBe(0);
    expect(state.generations).toEqual([]);
    expect(state.generationsTotal).toBe(0);
    expect(state.selectedImage).toBeNull();
  });

  it('generation/removed remove as imagens e escolhe o próximo job ativo', () => {
    const imageA = makeImage('img-a', { generation_id: 'gen-1' });
    const imageB = makeImage('img-b', { generation_id: 'gen-2' });
    const genA = makeGeneration('gen-1', {
      status: 'completed',
      images: [imageA],
    });
    const genB = makeGeneration('gen-2', { status: 'running', images: [imageB] });
    const genC = makeGeneration('gen-3', { status: 'queued' });
    const base = stateWith({
      images: [imageB, imageA],
      imagesTotal: 2,
      generations: [genA, genB, genC],
      generationsTotal: 3,
      activeJob: genB,
      selectedImage: imageB,
      lightboxImage: imageB,
    });
    const state = apply(base, {
      type: 'generation/removed',
      id: 'gen-2',
      imageIds: ['img-b'],
    });
    expect(state.images.map((image) => image.id)).toEqual(['img-a']);
    expect(state.imagesTotal).toBe(1);
    expect(state.generations.map((generation) => generation.id)).toEqual(['gen-1', 'gen-3']);
    expect(state.generationsTotal).toBe(2);
    expect(state.activeJob?.id).toBe('gen-3');
    expect(state.selectedImage?.id).toBe('img-a');
    expect(state.lightboxImage?.id).toBe('img-a');
  });

  it('active/cleared remove a geração inexistente e libera o job ativo', () => {
    const genA = makeGeneration('gen-1', { status: 'running' });
    const genB = makeGeneration('gen-2', { status: 'queued' });
    const base = stateWith({
      generations: [genA, genB],
      generationsTotal: 2,
      activeJob: genA,
    });
    const state = apply(base, { type: 'active/cleared', id: 'gen-1' });
    expect(state.generations.map((generation) => generation.id)).toEqual(['gen-2']);
    expect(state.generationsTotal).toBe(1);
    expect(state.activeJob?.id).toBe('gen-2');
  });
});

describe('seleção, lightbox e socket', () => {
  it('atualiza seleção, lightbox e status do socket', () => {
    const image = makeImage('img-1');
    const state = apply(
      initialStudioState,
      { type: 'selection/select', image },
      { type: 'lightbox/open', image },
      { type: 'socket/status', status: 'online' },
    );
    expect(state.selectedImage?.id).toBe('img-1');
    expect(state.lightboxImage?.id).toBe('img-1');
    expect(state.socketStatus).toBe('online');

    const cleared = apply(
      state,
      { type: 'selection/select', image: null },
      { type: 'lightbox/open', image: null },
      { type: 'socket/status', status: 'offline' },
    );
    expect(cleared.selectedImage).toBeNull();
    expect(cleared.lightboxImage).toBeNull();
    expect(cleared.socketStatus).toBe('offline');
  });
});

describe('actionForEvent', () => {
  const generation = makeGeneration('gen-1');
  const image = makeImage('img-1');

  it('traduz eventos relevantes para ações do reducer', () => {
    const cases: Array<[StudioEvent, StudioAction | null]> = [
      [{ type: 'generation.created', data: { generation } }, { type: 'generation/upsert', generation }],
      [{ type: 'generation.updated', data: { generation } }, { type: 'generation/upsert', generation }],
      [
        {
          type: 'generation.progress',
          data: {
            id: 'gen-1',
            status: 'running',
            progress: 50,
            current_step: 10,
            current_image: 0,
            total_steps: 20,
          },
        },
        {
          type: 'generation/progress',
          data: {
            id: 'gen-1',
            status: 'running',
            progress: 50,
            current_step: 10,
            current_image: 0,
            total_steps: 20,
          },
        },
      ],
      [
        { type: 'generation.deleted', data: { id: 'gen-1', image_ids: ['img-1'] } },
        { type: 'generation/removed', id: 'gen-1', imageIds: ['img-1'] },
      ],
      [{ type: 'image.created', data: { image } }, { type: 'image/created', image }],
      [
        { type: 'image.deleted', data: { id: 'img-1', generation_id: 'gen-1' } },
        { type: 'image/removed', id: 'img-1', generationId: 'gen-1' },
      ],
      [
        { type: 'engine.status', data: { engine: engine(true) } },
        { type: 'engine/set', engine: engine(true) },
      ],
      [{ type: 'queue.updated', data: { queued: 2, running: 1 } }, { type: 'queue/set', queue: { queued: 2, running: 1 } }],
    ];

    for (const [event, expected] of cases) {
      expect(actionForEvent(event)).toEqual(expected);
    }
  });

  it('ignora eventos informativos', () => {
    expect(actionForEvent({ type: 'hello', data: { version: '0.1.0' } })).toBeNull();
    expect(actionForEvent({ type: 'heartbeat', data: { ts: '2026-03-10T15:30:00Z' } })).toBeNull();
  });
});
