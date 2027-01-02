import { useCallback, useEffect, useReducer, useRef, useState } from 'react';
import {
  ApiError,
  cancelGeneration,
  createGeneration,
  deleteGeneration,
  deleteImage,
  errorMessage,
  getGeneration,
  getHealth,
  getModels,
  listGenerations,
  listImages,
  upscaleImage,
} from '../lib/api';
import { GENERATIONS_PAGE_SIZE, IMAGES_PAGE_SIZE } from '../lib/constants';
import {
  durationBetween,
  formatDuration,
  isActiveStatus,
  isTerminalStatus,
} from '../lib/format';
import type {
  GenerationOut,
  GenerationRequest,
  ImageOut,
  SocketStatus,
  StudioEvent,
  ToastMessage,
  UpscaleImageRequest,
} from '../types';
import {
  actionForEvent,
  initialStudioState,
  studioReducer,
  type StudioState,
} from './studioReducer';
import { useSocket } from './useSocket';
import { useToasts } from './useToasts';

export type ResourceKey = 'health' | 'models' | 'images' | 'generations';
export type LoadErrors = Record<ResourceKey, string | null>;

const NO_ERRORS: LoadErrors = { health: null, models: null, images: null, generations: null };
const MAX_RECONNECT_PAGE = 100;

export interface StudioController {
  state: StudioState;
  toasts: ToastMessage[];
  dismissToast: (id: number) => void;
  notify: (kind: ToastMessage['kind'], title: string, message?: string) => void;
  loadErrors: LoadErrors;
  healthChecking: boolean;
  submitting: boolean;
  cancelling: boolean;
  cancellingId: string | null;
  loadingMoreImages: boolean;
  loadingMoreGenerations: boolean;
  refreshAll: () => Promise<void>;
  refreshHealth: () => Promise<boolean>;
  refreshModels: () => Promise<boolean>;
  loadMoreImages: () => Promise<void>;
  loadMoreGenerations: () => Promise<void>;
  submitGeneration: (payload: GenerationRequest) => Promise<GenerationOut | null>;
  registerGeneration: (generation: GenerationOut) => void;
  upscaleImageById: (id: string, payload?: UpscaleImageRequest) => Promise<GenerationOut | null>;
  cancelGeneration: (id: string) => Promise<boolean>;
  deleteImageById: (id: string) => Promise<boolean>;
  deleteGenerationById: (id: string) => Promise<boolean>;
  selectImage: (image: ImageOut | null) => void;
  openLightbox: (image: ImageOut | null) => void;
}

export function useStudio(): StudioController {
  const [state, dispatch] = useReducer(studioReducer, initialStudioState);
  const stateRef = useRef(state);
  // Mantém o ref sincronizado já durante o render para uso em callbacks assíncronos.
  stateRef.current = state;

  const { toasts, notify, dismiss } = useToasts();
  const [loadErrors, setLoadErrors] = useState<LoadErrors>(NO_ERRORS);
  const [healthChecking, setHealthChecking] = useState(true);
  const [submitting, setSubmitting] = useState(false);
  const [cancellingId, setCancellingId] = useState<string | null>(null);
  const cancellingRef = useRef(false);
  const [loadingMoreImages, setLoadingMoreImages] = useState(false);
  const [loadingMoreGenerations, setLoadingMoreGenerations] = useState(false);

  const imagesOffsetRef = useRef(0);
  const generationsOffsetRef = useRef(0);
  const notifiedFinishRef = useRef<Set<string>>(new Set());
  const socketStatusRef = useRef<SocketStatus>('connecting');
  const engineOfflineNotifiedRef = useRef(false);
  const engineOfflineSinceRef = useRef<number | null>(null);

  const setLoadError = useCallback((key: ResourceKey, message: string | null) => {
    setLoadErrors((previous) => (previous[key] === message ? previous : { ...previous, [key]: message }));
  }, []);

  // ------------------------------------------------------------------ carregamentos REST
  const refreshHealth = useCallback(async (): Promise<boolean> => {
    setHealthChecking(true);
    try {
      const health = await getHealth();
      dispatch({ type: 'health/loaded', health });
      setLoadError('health', null);
      return true;
    } catch (error) {
      setLoadError('health', errorMessage(error));
      return false;
    } finally {
      setHealthChecking(false);
    }
  }, [setLoadError]);

  const refreshModels = useCallback(async (): Promise<boolean> => {
    try {
      const data = await getModels();
      dispatch({ type: 'models/loaded', data });
      setLoadError('models', null);
      return true;
    } catch (error) {
      if (!stateRef.current.modelsLoaded) setLoadError('models', errorMessage(error));
      return false;
    }
  }, [setLoadError]);

  const refreshImages = useCallback(async (): Promise<void> => {
    const limit = Math.min(
      MAX_RECONNECT_PAGE,
      Math.max(IMAGES_PAGE_SIZE, stateRef.current.images.length),
    );
    try {
      const data = await listImages(limit, 0);
      imagesOffsetRef.current = data.items.length;
      dispatch({ type: 'images/loaded', items: data.items, total: data.total });
      setLoadError('images', null);
    } catch (error) {
      if (!stateRef.current.imagesLoaded) setLoadError('images', errorMessage(error));
    }
  }, [setLoadError]);

  const refreshGenerations = useCallback(async (): Promise<void> => {
    const limit = Math.min(
      MAX_RECONNECT_PAGE,
      Math.max(GENERATIONS_PAGE_SIZE, stateRef.current.generations.length),
    );
    try {
      const data = await listGenerations(limit, 0);
      generationsOffsetRef.current = data.items.length;
      dispatch({ type: 'generations/loaded', items: data.items, total: data.total });
      setLoadError('generations', null);
    } catch (error) {
      if (!stateRef.current.generationsLoaded) {
        setLoadError('generations', errorMessage(error));
      }
    }
  }, [setLoadError]);

  const refreshModelsIfLoaded = refreshModels;

  // ------------------------------------------------------------------ eventos em tempo real
  const applyGenerationFromServer = useCallback(
    (generation: GenerationOut, options: { notifyFinish?: boolean } = {}) => {
      const previous = stateRef.current;
      const wasTrackedActive =
        previous.activeJob?.id === generation.id ||
        (!previous.activeJob &&
          previous.generations.some(
            (item) => item.id === generation.id && isActiveStatus(item.status),
          ));

      if (
        options.notifyFinish !== false &&
        wasTrackedActive &&
        isTerminalStatus(generation.status) &&
        !notifiedFinishRef.current.has(generation.id)
      ) {
        notifiedFinishRef.current.add(generation.id);
        if (notifiedFinishRef.current.size > 200) {
          const oldest = notifiedFinishRef.current.values().next().value;
          if (oldest) notifiedFinishRef.current.delete(oldest);
        }

        if (generation.status === 'completed') {
          const seconds = durationBetween(
            generation.started_at ?? generation.created_at,
            generation.completed_at,
          );
          const total = generation.images.length;
          notify(
            'success',
            total === 1 ? 'Imagem pronta!' : `${total} imagens prontas!`,
            seconds !== null
              ? `Geração concluída em ${formatDuration(seconds)}.`
              : 'Sua criação já está disponível no resultado e na galeria.',
          );
        } else if (generation.status === 'failed') {
          notify(
            'error',
            'A geração falhou',
            generation.error ?? 'O motor retornou um erro inesperado.',
          );
        } else if (generation.status === 'cancelled') {
          notify(
            'info',
            'Geração cancelada',
            'A geração foi interrompida. As imagens já concluídas permanecem no histórico.',
          );
        }
      }

      dispatch({ type: 'generation/upsert', generation });
    },
    [notify],
  );

  const handleEvent = useCallback(
    (event: StudioEvent) => {
      if (event.type === 'generation.updated') {
        applyGenerationFromServer(event.data.generation);
        return;
      }

      if (event.type === 'engine.status') {
        const previous = stateRef.current.engine;
        const next = event.data.engine;
        dispatch({ type: 'engine/set', engine: next });
        setLoadError('health', null);
        if (previous && previous.online !== next.online) {
          if (next.online) {
            const wasNotified = engineOfflineNotifiedRef.current;
            const offlineMs = engineOfflineSinceRef.current
              ? Date.now() - engineOfflineSinceRef.current
              : 0;
            engineOfflineNotifiedRef.current = false;
            engineOfflineSinceRef.current = null;
            // Só notifica reconexão se o offline foi real e notificado (não após oscilação breve).
            if (wasNotified && offlineMs >= 5000) {
              notify('success', 'ComfyUI reconectado', 'O motor de geração voltou a responder.');
            }
            void refreshModelsIfLoaded();
          } else {
            engineOfflineSinceRef.current = Date.now();
            engineOfflineNotifiedRef.current = true;
            notify(
              'error',
              'Motor ComfyUI offline',
              next.error ?? 'O ComfyUI deixou de responder após múltiplas tentativas.',
            );
          }
        }
        return;
      }

      const action = actionForEvent(event);
      if (action) dispatch(action);
    },
    [applyGenerationFromServer, notify, refreshModelsIfLoaded, setLoadError],
  );

  const bootstrap = useCallback(async (): Promise<void> => {
    await Promise.allSettled([
      refreshHealth(),
      refreshModels(),
      refreshImages(),
      refreshGenerations(),
    ]);
  }, [refreshHealth, refreshModels, refreshImages, refreshGenerations]);

  /** Reconciliou REST + WebSocket: recarrega dados e finaliza o job ativo se ele terminou offline. */
  const resync = useCallback(async (): Promise<void> => {
    await bootstrap();
    const activeId = stateRef.current.activeJob?.id;
    if (!activeId) return;
    try {
      const generation = await getGeneration(activeId);
      applyGenerationFromServer(generation);
    } catch (error) {
      if (error instanceof ApiError && error.status === 404) {
        dispatch({ type: 'active/cleared', id: activeId });
      }
    }
  }, [bootstrap, applyGenerationFromServer]);

  useEffect(() => {
    void resync();
    // Executa apenas na montagem; reconexões do WebSocket chamam resync novamente.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleSocketOpen = useCallback(() => {
    void resync();
  }, [resync]);

  const socketStatus = useSocket({ onEvent: handleEvent, onOpen: handleSocketOpen });
  const previousSocketStatusRef = useRef<SocketStatus>('connecting');

  useEffect(() => {
    socketStatusRef.current = socketStatus;
    dispatch({ type: 'socket/status', status: socketStatus });
    const previous = previousSocketStatusRef.current;
    if (previous === 'online' && socketStatus === 'offline') {
      notify(
        'error',
        'Conexão com o servidor local perdida',
        'O WebSocket do backend desconectou. Reconectando automaticamente…',
      );
    }
    previousSocketStatusRef.current = socketStatus;
  }, [socketStatus, notify]);

  // ------------------------------------------------------------------ paginação
  const loadMoreImages = useCallback(async (): Promise<void> => {
    const snapshot = stateRef.current;
    if (loadingMoreImages || snapshot.images.length >= snapshot.imagesTotal) return;
    setLoadingMoreImages(true);
    try {
      const data = await listImages(IMAGES_PAGE_SIZE, imagesOffsetRef.current);
      imagesOffsetRef.current += data.items.length;
      dispatch({ type: 'images/appended', items: data.items, total: data.total });
    } catch (error) {
      notify('error', 'Não foi possível carregar mais imagens', errorMessage(error));
    } finally {
      setLoadingMoreImages(false);
    }
  }, [loadingMoreImages, notify]);

  const loadMoreGenerations = useCallback(async (): Promise<void> => {
    const snapshot = stateRef.current;
    if (loadingMoreGenerations || snapshot.generations.length >= snapshot.generationsTotal) {
      return;
    }
    setLoadingMoreGenerations(true);
    try {
      const data = await listGenerations(
        GENERATIONS_PAGE_SIZE,
        generationsOffsetRef.current,
      );
      generationsOffsetRef.current += data.items.length;
      dispatch({ type: 'generations/appended', items: data.items, total: data.total });
    } catch (error) {
      notify('error', 'Não foi possível carregar mais gerações', errorMessage(error));
    } finally {
      setLoadingMoreGenerations(false);
    }
  }, [loadingMoreGenerations, notify]);

  // ------------------------------------------------------------------ comandos do usuário
  const submitGeneration = useCallback(
    async (payload: GenerationRequest): Promise<GenerationOut | null> => {
      setSubmitting(true);
      try {
        const generation = await createGeneration(payload);
        applyGenerationFromServer(generation);
        return generation;
      } catch (error) {
        notify('error', 'Não foi possível iniciar a geração', errorMessage(error));
        if (error instanceof ApiError && error.status === 503) void refreshHealth();
        return null;
      } finally {
        setSubmitting(false);
      }
    },
    [applyGenerationFromServer, notify, refreshHealth],
  );

  const registerGeneration = useCallback(
    (generation: GenerationOut): void => {
      applyGenerationFromServer(generation, { notifyFinish: false });
    },
    [applyGenerationFromServer],
  );

  const upscaleImageById = useCallback(
    async (id: string, payload: UpscaleImageRequest = {}): Promise<GenerationOut | null> => {
      setSubmitting(true);
      try {
        const generation = await upscaleImage(id, payload);
        applyGenerationFromServer(generation);
        return generation;
      } catch (error) {
        notify('error', 'Não foi possível aprimorar a imagem', errorMessage(error));
        if (error instanceof ApiError && error.status === 503) void refreshHealth();
        return null;
      } finally {
        setSubmitting(false);
      }
    },
    [applyGenerationFromServer, notify, refreshHealth],
  );

  const cancelGenerationById = useCallback(
    async (id: string): Promise<boolean> => {
      if (cancellingRef.current) return false;
      cancellingRef.current = true;
      setCancellingId(id);
      try {
        const updated = await cancelGeneration(id);
        applyGenerationFromServer(updated);
        // Gerações na fila já retornam canceladas; gerações em execução são finalizadas
        // de forma assíncrona e notificadas pelo evento generation.updated.
        if (updated.status === 'cancelled' && !notifiedFinishRef.current.has(id)) {
          notifiedFinishRef.current.add(id);
          notify(
            'info',
            'Geração cancelada',
            'A geração foi interrompida. As imagens já concluídas permanecem no histórico.',
          );
        }
        return true;
      } catch (error) {
        notify('error', 'Não foi possível cancelar a geração', errorMessage(error));
        if (error instanceof ApiError && error.status === 409) {
          try {
            const latest = await getGeneration(id);
            applyGenerationFromServer(latest);
          } catch {
            // O job pode ter sido removido; a resincronização via eventos corrige o estado.
          }
        }
        return false;
      } finally {
        cancellingRef.current = false;
        setCancellingId(null);
      }
    },
    [applyGenerationFromServer, notify],
  );

  const selectImage = useCallback((image: ImageOut | null) => {
    dispatch({ type: 'selection/select', image });
  }, []);

  const openLightbox = useCallback((image: ImageOut | null) => {
    dispatch({ type: 'lightbox/open', image });
  }, []);

  const deleteImageById = useCallback(
    async (id: string): Promise<boolean> => {
      try {
        await deleteImage(id);
        if (socketStatusRef.current !== 'online') {
          const snapshot = stateRef.current;
          const generationId =
            snapshot.images.find((image) => image.id === id)?.generation_id ??
            snapshot.lightboxImage?.generation_id ??
            snapshot.selectedImage?.generation_id ??
            '';
          dispatch({ type: 'image/removed', id, generationId });
        }
        return true;
      } catch (error) {
        notify('error', 'Não foi possível excluir a imagem', errorMessage(error));
        return false;
      }
    },
    [notify],
  );

  const deleteGenerationById = useCallback(
    async (id: string): Promise<boolean> => {
      try {
        await deleteGeneration(id);
        if (socketStatusRef.current !== 'online') {
          const snapshot = stateRef.current;
          const generation = snapshot.generations.find((item) => item.id === id);
          const imageIds = generation?.images.map((image) => image.id) ?? [];
          dispatch({ type: 'generation/removed', id, imageIds });
        }
        return true;
      } catch (error) {
        notify('error', 'Não foi possível excluir a geração', errorMessage(error));
        return false;
      }
    },
    [notify],
  );

  return {
    state,
    toasts,
    dismissToast: dismiss,
    notify,
    loadErrors,
    healthChecking,
    submitting,
    cancelling: state.activeJob !== null && cancellingId === state.activeJob.id,
    cancellingId,
    loadingMoreImages,
    loadingMoreGenerations,
    refreshAll: resync,
    refreshHealth,
    refreshModels,
    loadMoreImages,
    loadMoreGenerations,
    submitGeneration,
    registerGeneration,
    upscaleImageById,
    cancelGeneration: cancelGenerationById,
    deleteImageById,
    deleteGenerationById,
    selectImage,
    openLightbox,
  };
}
