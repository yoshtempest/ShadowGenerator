import { isActiveStatus, isTerminalStatus } from '../lib/format';
import type {
  AssetInfo,
  EngineStatus,
  GenerationOut,
  HealthResponse,
  ImageOut,
  ModelInfo,
  ModelListOut,
  ProgressEventData,
  QueueStats,
  SocketStatus,
  StudioEvent,
  StylePresetInfo,
  SystemResources,
  TempestStatus,
} from '../types';

export interface StudioState {
  engine: EngineStatus | null;
  system: SystemResources | null;
  tempest: TempestStatus | null;
  queue: QueueStats;
  models: ModelInfo[];
  defaultModel: string | null;
  modelsDir: string;
  supportedFamilies: string[];
  vaes: AssetInfo[];
  upscalers: AssetInfo[];
  loras: AssetInfo[];
  embeddings: AssetInfo[];
  defaultVae: string | null;
  defaultUpscaler: string | null;
  styles: StylePresetInfo[];
  modelsLoaded: boolean;
  images: ImageOut[];
  imagesTotal: number;
  imagesLoaded: boolean;
  generations: GenerationOut[];
  generationsTotal: number;
  generationsLoaded: boolean;
  activeJob: GenerationOut | null;
  selectedImage: ImageOut | null;
  lightboxImage: ImageOut | null;
  socketStatus: SocketStatus;
}

export const initialStudioState: StudioState = {
  engine: null,
  system: null,
  tempest: null,
  queue: { queued: 0, running: 0 },
  models: [],
  defaultModel: null,
  modelsDir: '',
  supportedFamilies: [],
  vaes: [],
  upscalers: [],
  loras: [],
  embeddings: [],
  defaultVae: null,
  defaultUpscaler: null,
  styles: [],
  modelsLoaded: false,
  images: [],
  imagesTotal: 0,
  imagesLoaded: false,
  generations: [],
  generationsTotal: 0,
  generationsLoaded: false,
  activeJob: null,
  selectedImage: null,
  lightboxImage: null,
  socketStatus: 'connecting',
};

export type StudioAction =
  | { type: 'health/loaded'; health: HealthResponse }
  | { type: 'engine/set'; engine: EngineStatus }
  | { type: 'queue/set'; queue: QueueStats }
  | { type: 'models/loaded'; data: ModelListOut }
  | { type: 'images/loaded'; items: ImageOut[]; total: number }
  | { type: 'images/appended'; items: ImageOut[]; total: number }
  | { type: 'generations/loaded'; items: GenerationOut[]; total: number }
  | { type: 'generations/appended'; items: GenerationOut[]; total: number }
  | { type: 'image/created'; image: ImageOut }
  | { type: 'image/removed'; id: string; generationId: string }
  | { type: 'generation/upsert'; generation: GenerationOut }
  | { type: 'generation/progress'; data: ProgressEventData }
  | { type: 'generation/removed'; id: string; imageIds: string[] }
  | { type: 'active/cleared'; id: string }
  | { type: 'selection/select'; image: ImageOut | null }
  | { type: 'lightbox/open'; image: ImageOut | null }
  | { type: 'socket/status'; status: SocketStatus };

function dedupeById<T extends { id: string }>(items: T[]): T[] {
  const seen = new Set<string>();
  const result: T[] = [];
  for (const item of items) {
    if (seen.has(item.id)) continue;
    seen.add(item.id);
    result.push(item);
  }
  return result;
}

/** Escolhe o próximo trabalho ativo para acompanhar: primeiro em execução, depois o primeiro da fila. */
export function pickActiveJob(generations: GenerationOut[]): GenerationOut | null {
  return (
    generations.find((generation) => generation.status === 'running') ??
    generations.find((generation) => generation.status === 'queued') ??
    null
  );
}

function applyGenerationUpsert(state: StudioState, generation: GenerationOut): StudioState {
  const index = state.generations.findIndex((item) => item.id === generation.id);
  const isNew = index === -1;
  if (
    index !== -1 &&
    isTerminalStatus(state.generations[index]!.status) &&
    isActiveStatus(generation.status)
  ) {
    // Resposta HTTP atrasada ou evento fora de ordem: um job terminal nunca volta a ativo.
    return state;
  }
  const generations = isNew
    ? [generation, ...state.generations]
    : state.generations.map((item) => (item.id === generation.id ? generation : item));
  const generationsTotal = isNew ? state.generationsTotal + 1 : state.generationsTotal;

  let activeJob = state.activeJob;
  let selectedImage = state.selectedImage;

  if (activeJob && activeJob.id === generation.id) {
    if (isActiveStatus(generation.status)) {
      activeJob = generation;
    } else {
      if (generation.status === 'completed' && generation.images.length > 0) {
        selectedImage = generation.images[0];
      }
      activeJob = pickActiveJob(generations);
    }
  } else if (!activeJob && isActiveStatus(generation.status)) {
    activeJob = generation;
  } else if (activeJob) {
    const fresh = generations.find((item) => item.id === activeJob?.id);
    if (fresh) activeJob = fresh;
  }

  return {
    ...state,
    generations,
    generationsTotal,
    activeJob,
    selectedImage,
  };
}

function applyTerminalTransition(state: StudioState, generation: GenerationOut): StudioState {
  const next: StudioState = { ...state };
  if (state.activeJob?.id === generation.id) {
    if (generation.status === 'completed' && generation.images.length > 0) {
      next.selectedImage = generation.images[0];
    }
    const remaining = state.generations.map((item) =>
      item.id === generation.id ? generation : item,
    );
    next.activeJob = pickActiveJob(remaining);
  }
  return next;
}

export function studioReducer(state: StudioState, action: StudioAction): StudioState {
  switch (action.type) {
    case 'health/loaded':
      return {
        ...state,
        engine: action.health.engine,
        system: action.health.system ?? state.system,
        tempest: action.health.tempest ?? state.tempest,
        queue: action.health.queue,
      };

    case 'engine/set':
      return { ...state, engine: action.engine };

    case 'queue/set':
      return { ...state, queue: action.queue };

    case 'models/loaded':
      return {
        ...state,
        models: action.data.models,
        defaultModel: action.data.default_model,
        modelsDir: action.data.models_dir,
        supportedFamilies: action.data.supported_families,
        vaes: action.data.vaes ?? [],
        upscalers: action.data.upscalers ?? [],
        loras: action.data.loras ?? [],
        embeddings: action.data.embeddings ?? [],
        defaultVae: action.data.default_vae ?? null,
        defaultUpscaler: action.data.default_upscaler ?? null,
        styles: action.data.styles ?? [],
        modelsLoaded: true,
      };

    case 'images/loaded': {
      const items = dedupeById(action.items);
      let selectedImage = state.selectedImage;
      let lightboxImage = state.lightboxImage;

      const selectedWasLoaded =
        selectedImage !== null && state.images.some((image) => image.id === selectedImage?.id);
      if (
        selectedImage &&
        selectedWasLoaded &&
        !items.some((image) => image.id === selectedImage?.id)
      ) {
        selectedImage = items[0] ?? null;
      }
      if (!selectedImage && !state.activeJob) {
        selectedImage = items[0] ?? null;
      }

      const lightboxWasLoaded =
        lightboxImage !== null && state.images.some((image) => image.id === lightboxImage?.id);
      if (
        lightboxImage &&
        lightboxWasLoaded &&
        !items.some((image) => image.id === lightboxImage?.id)
      ) {
        lightboxImage = items[0] ?? null;
      }

      return {
        ...state,
        images: items,
        imagesTotal: action.total,
        imagesLoaded: true,
        selectedImage,
        lightboxImage,
      };
    }

    case 'images/appended': {
      const existing = new Set(state.images.map((image) => image.id));
      const images = [
        ...state.images,
        ...action.items.filter((image) => !existing.has(image.id)),
      ];
      return {
        ...state,
        images,
        imagesTotal: action.total,
        imagesLoaded: true,
        selectedImage: state.selectedImage ?? (!state.activeJob ? (images[0] ?? null) : null),
      };
    }

    case 'generations/loaded': {
      const generations = dedupeById(action.items);
      let activeJob = state.activeJob;
      if (activeJob) {
        const refreshed = generations.find((item) => item.id === activeJob?.id);
        if (refreshed) {
          activeJob = isActiveStatus(refreshed.status) ? refreshed : pickActiveJob(generations);
        }
      } else {
        activeJob = pickActiveJob(generations);
      }
      return {
        ...state,
        generations,
        generationsTotal: action.total,
        generationsLoaded: true,
        activeJob,
      };
    }

    case 'generations/appended': {
      const existing = new Set(state.generations.map((generation) => generation.id));
      const generations = [
        ...state.generations,
        ...action.items.filter((generation) => !existing.has(generation.id)),
      ];
      return {
        ...state,
        generations,
        generationsTotal: action.total,
        generationsLoaded: true,
        activeJob: state.activeJob ?? pickActiveJob(generations),
      };
    }

    case 'image/created': {
      const exists = state.images.some((image) => image.id === action.image.id);
      const images = exists
        ? state.images.map((image) => (image.id === action.image.id ? action.image : image))
        : [action.image, ...state.images];
      return {
        ...state,
        images,
        imagesTotal: exists ? state.imagesTotal : state.imagesTotal + 1,
        selectedImage:
          state.selectedImage ?? (!state.activeJob && !exists ? action.image : null),
      };
    }

    case 'image/removed': {
      const images = state.images.filter((image) => image.id !== action.id);
      const generations = state.generations.map((generation) =>
        generation.id === action.generationId
          ? {
              ...generation,
              images: generation.images.filter((image) => image.id !== action.id),
            }
          : generation,
      );
      return {
        ...state,
        images,
        imagesTotal: Math.max(0, state.imagesTotal - 1),
        generations,
        selectedImage:
          state.selectedImage?.id === action.id ? (images[0] ?? null) : state.selectedImage,
        lightboxImage:
          state.lightboxImage?.id === action.id ? (images[0] ?? null) : state.lightboxImage,
      };
    }

    case 'generation/upsert': {
      const next = applyGenerationUpsert(state, action.generation);
      return applyTerminalTransition(next, action.generation);
    }

    case 'generation/progress': {
      const data = action.data;
      const existing = state.generations.find((generation) => generation.id === data.id);
      if (!existing || isTerminalStatus(existing.status)) {
        // Progresso atrasado de um job já finalizado não deve reativá-lo.
        return state;
      }
      // Nunca exibe 100% enquanto ainda está em execução.
      const safeProgress =
        data.status === 'running' ? Math.min(99, data.progress) : data.progress;
      const generations = state.generations.map((generation) =>
        generation.id === data.id
          ? {
              ...generation,
              status: data.status,
              stage: data.stage ?? generation.stage,
              stage_label: data.stage_label ?? generation.stage_label,
              progress: safeProgress,
              current_step: data.current_step,
              current_image: data.current_image,
              total_steps: data.total_steps,
            }
          : generation,
      );
      let activeJob = state.activeJob;
      if (activeJob?.id === data.id) {
        activeJob = {
          ...activeJob,
          status: data.status,
          stage: data.stage ?? activeJob.stage,
          stage_label: data.stage_label ?? activeJob.stage_label,
          progress: safeProgress,
          current_step: data.current_step,
          current_image: data.current_image,
          total_steps: data.total_steps,
        };
      } else if (!activeJob) {
        const found = generations.find((generation) => generation.id === data.id);
        if (found && isActiveStatus(found.status)) activeJob = found;
      }
      return { ...state, generations, activeJob };
    }

    case 'generation/removed': {
      const removedIds = new Set(action.imageIds);
      const removedCount = state.images.filter((image) => removedIds.has(image.id)).length;
      const images = state.images.filter((image) => !removedIds.has(image.id));
      const generations = state.generations.filter(
        (generation) => generation.id !== action.id,
      );
      return {
        ...state,
        images,
        imagesTotal: Math.max(0, state.imagesTotal - removedCount),
        generations,
        generationsTotal: Math.max(0, state.generationsTotal - 1),
        activeJob:
          state.activeJob?.id === action.id ? pickActiveJob(generations) : state.activeJob,
        selectedImage:
          state.selectedImage && removedIds.has(state.selectedImage.id)
            ? (images[0] ?? null)
            : state.selectedImage,
        lightboxImage:
          state.lightboxImage && removedIds.has(state.lightboxImage.id)
            ? (images[0] ?? null)
            : state.lightboxImage,
      };
    }

    case 'active/cleared': {
      const generations = state.generations.filter(
        (generation) => generation.id !== action.id,
      );
      return {
        ...state,
        generations,
        generationsTotal:
          generations.length === state.generations.length
            ? state.generationsTotal
            : Math.max(0, state.generationsTotal - 1),
        activeJob:
          state.activeJob?.id === action.id ? pickActiveJob(generations) : state.activeJob,
      };
    }

    case 'selection/select':
      return { ...state, selectedImage: action.image };

    case 'lightbox/open':
      return { ...state, lightboxImage: action.image };

    case 'socket/status':
      return { ...state, socketStatus: action.status };

    default:
      return state;
  }
}

/** Traduz um evento do WebSocket em uma ação do reducer (ou null quando não há efeito local). */
export function actionForEvent(event: StudioEvent): StudioAction | null {
  switch (event.type) {
    case 'generation.created':
    case 'generation.updated':
      return { type: 'generation/upsert', generation: event.data.generation };
    case 'generation.progress':
    case 'generation.stage':
      return { type: 'generation/progress', data: event.data };
    case 'generation.deleted':
      return { type: 'generation/removed', id: event.data.id, imageIds: event.data.image_ids };
    case 'image.created':
      return { type: 'image/created', image: event.data.image };
    case 'image.deleted':
      return {
        type: 'image/removed',
        id: event.data.id,
        generationId: event.data.generation_id,
      };
    case 'engine.status':
      return { type: 'engine/set', engine: event.data.engine };
    case 'queue.updated':
      return { type: 'queue/set', queue: event.data };
    default:
      return null;
  }
}
