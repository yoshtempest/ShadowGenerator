import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { Chat } from './components/Chat/Chat';
import { Composer } from './components/Composer/Composer';
import { ConfirmDialog } from './components/ConfirmDialog/ConfirmDialog';
import { EngineBanner } from './components/EngineBanner/EngineBanner';
import { Gallery } from './components/Gallery/Gallery';
import { Header, type AppView } from './components/Header/Header';
import { Lightbox } from './components/Lightbox/Lightbox';
import { Toasts } from './components/Toasts/Toasts';
import { Viewer } from './components/Viewer/Viewer';
import { useChat } from './hooks/useChat';
import { useStudio } from './hooks/useStudio';
import { chatOptionsFromRequest } from './lib/chat';
import { DEFAULT_PROFILE_LIMITS, EXAMPLE_PROMPT, LIMITS } from './lib/constants';
import {
  applyImageAsImg2Img,
  applyImageToForm,
  buildGenerationRequest,
  estimateGenerationCost,
  loadForm,
  resolveDimensions,
  saveForm,
  type ComposerForm,
} from './lib/form';
import {
  formatDuration,
  friendlyModelName,
  styleLabel,
  truncate,
} from './lib/format';
import type {
  ChatConversationSummaryOut,
  GenerationOut,
  GenerationRequest,
  ImageOut,
  UpscaleImageRequest,
} from './types';
import styles from './App.module.css';

type ConfirmState =
  | { kind: 'delete-image'; image: ImageOut }
  | { kind: 'delete-generation'; generation: GenerationOut }
  | { kind: 'cancel-generation'; generation: GenerationOut }
  | { kind: 'delete-conversation'; conversation: ChatConversationSummaryOut }
  | { kind: 'heavy-generation'; payload: GenerationRequest; estimatedSeconds: number };

interface ConfirmContent {
  title: string;
  message: ReactNode;
  confirmLabel: string;
  cancelLabel: string;
  tone: 'danger' | 'primary';
}

const NARROW_QUERY = '(max-width: 1080px)';

function scrollBehavior(): ScrollBehavior {
  if (typeof window === 'undefined' || !window.matchMedia) return 'auto';
  return window.matchMedia('(prefers-reduced-motion: reduce)').matches ? 'auto' : 'smooth';
}

export default function App() {
  const {
    state,
    toasts,
    dismissToast,
    notify,
    loadErrors,
    healthChecking,
    submitting,
    cancelling,
    cancellingId,
    loadingMoreImages,
    loadingMoreGenerations,
    refreshAll,
    refreshHealth,
    refreshModels,
    loadMoreImages,
    loadMoreGenerations,
    submitGeneration,
    registerGeneration,
    upscaleImageById,
    cancelGeneration,
    deleteImageById,
    deleteGenerationById,
    selectImage,
    openLightbox,
  } = useStudio();

  const [form, setForm] = useState<ComposerForm>(() => loadForm());
  const [confirm, setConfirm] = useState<ConfirmState | null>(null);
  const [confirmLoading, setConfirmLoading] = useState(false);
  const [view, setView] = useState<AppView>('studio');
  const viewerRef = useRef<HTMLDivElement>(null);

  const chat = useChat({
    onGeneration: registerGeneration,
    notify,
  });

  // ---------------------------------------------------------------- formulário
  const updateForm = useCallback((patch: Partial<ComposerForm>) => {
    setForm((current) => ({ ...current, ...patch }));
  }, []);

  useEffect(() => {
    const timer = window.setTimeout(() => saveForm(form), 300);
    return () => window.clearTimeout(timer);
  }, [form]);

  // Garante que o modelo selecionado exista entre os suportados após carregar/atualizar a lista.
  useEffect(() => {
    if (!state.modelsLoaded) return;
    const supported = state.models.filter((model) => model.supported);
    if (supported.length === 0) return;
    setForm((current) => {
      if (supported.some((model) => model.name === current.model)) return current;
      const fallback =
        supported.find((model) => model.name === state.defaultModel)?.name ??
        supported[0]?.name ??
        '';
      if (current.model === fallback) return current;
      return { ...current, model: fallback };
    });
  }, [state.modelsLoaded, state.models, state.defaultModel]);

  // ---------------------------------------------------------------- rolagem
  const scrollToComposer = useCallback((focusPrompt = false) => {
    window.scrollTo({ top: 0, behavior: scrollBehavior() });
    if (focusPrompt) {
      window.setTimeout(() => {
        const field = document.getElementById('prompt');
        if (field instanceof HTMLTextAreaElement) field.focus({ preventScroll: true });
      }, 260);
    }
  }, []);

  const revealViewerOnNarrowScreen = useCallback(() => {
    if (window.matchMedia(NARROW_QUERY).matches) {
      viewerRef.current?.scrollIntoView({ behavior: scrollBehavior(), block: 'start' });
    }
  }, []);

  // ---------------------------------------------------------------- ações
  const handleRefreshStatus = useCallback(() => {
    void (async () => {
      const ok = await refreshHealth();
      if (ok) {
        void refreshModels();
      } else {
        await refreshAll();
      }
    })();
  }, [refreshAll, refreshHealth, refreshModels]);

  const handleGenerate = useCallback(
    async (payload: GenerationRequest, estimatedSeconds = 0): Promise<GenerationOut | null> => {
      if (estimatedSeconds > LIMITS.heavyEstimateConfirmSeconds) {
        setConfirm({ kind: 'heavy-generation', payload, estimatedSeconds });
        return null;
      }
      const generation = await submitGeneration(payload);
      if (generation) revealViewerOnNarrowScreen();
      return generation;
    },
    [revealViewerOnNarrowScreen, submitGeneration],
  );

  const handleChatSend = useCallback(
    async (message: string): Promise<boolean> => {
      const request = buildGenerationRequest(form);
      return chat.sendMessage(message, chatOptionsFromRequest(request));
    },
    [chat.sendMessage, form],
  );

  const handleNewChat = useCallback(() => {
    chat.startNewChat();
    setView('chat');
  }, [chat.startNewChat]);

  const handleAdjustChatInStudio = useCallback(() => {
    const rawPrompt =
      chat.activeConversation?.current_prompt ?? chat.activeConversation?.state?.current_prompt;
    const contextPrompt = typeof rawPrompt === 'string' ? rawPrompt.trim() : '';
    if (contextPrompt) updateForm({ prompt: contextPrompt });
    setView('studio');
    scrollToComposer(true);
  }, [chat.activeConversation, scrollToComposer, updateForm]);

  const handleUpscale = useCallback(
    (image: ImageOut, options: UpscaleImageRequest = {}) => {
      void (async () => {
        const generation = await upscaleImageById(image.id, {
          upscale_factor: 2,
          sharpen: true,
          ...options,
        });
        if (generation) revealViewerOnNarrowScreen();
      })();
    },
    [revealViewerOnNarrowScreen, upscaleImageById],
  );

  const handleImg2Img = useCallback(
    (image: ImageOut) => {
      openLightbox(null);
      setForm((current) => applyImageAsImg2Img(current, image));
      notify(
        'info',
        'Modo refino (img2img) ativo',
        'Ajuste o denoise (0,30–0,45 recomendado) e clique em Gerar imagem.',
      );
      scrollToComposer(false);
    },
    [notify, openLightbox, scrollToComposer],
  );

  const handleUseExample = useCallback(() => {
    updateForm({ prompt: EXAMPLE_PROMPT });
    scrollToComposer(true);
  }, [scrollToComposer, updateForm]);

  const handleSelectImage = useCallback(
    (image: ImageOut) => {
      selectImage(image);
      revealViewerOnNarrowScreen();
    },
    [revealViewerOnNarrowScreen, selectImage],
  );

  const handleReuse = useCallback(
    (image: ImageOut) => {
      openLightbox(null);
      setForm((current) => {
        const next = applyImageToForm(current, image);
        const usable = state.models.some(
          (model) => model.supported && model.name === image.model,
        );
        if (!usable) {
          next.model =
            state.models.find(
              (model) => model.supported && model.name === state.defaultModel,
            )?.name ??
            state.models.find((model) => model.supported)?.name ??
            current.model;
        }
        // Se um VAE/upscaler/LoRA usado na imagem não estiver mais instalado,
        // volta para a opção automática (ou remove o LoRA) em vez de bloquear o envio.
        if (
          next.vae !== 'auto' &&
          next.vae !== 'embedded' &&
          !state.vaes.some((asset) => asset.name === next.vae)
        ) {
          next.vae = 'auto';
        }
        if (
          next.upscaleFactor > 0 &&
          next.upscaler &&
          !state.upscalers.some((asset) => asset.name === next.upscaler)
        ) {
          next.upscaler = '';
          if (state.upscalers.length === 0) next.upscaleFactor = 0;
        }
        if (next.loras.length > 0) {
          next.loras = next.loras.filter((lora) =>
            state.loras.some((asset) => asset.name === lora.name),
          );
        }
        return next;
      });
      notify(
        'info',
        'Parâmetros carregados',
        'O formulário foi preenchido com os dados desta imagem.',
      );
      scrollToComposer(false);
    },
    [
      notify,
      openLightbox,
      scrollToComposer,
      state.defaultModel,
      state.loras,
      state.models,
      state.upscalers,
      state.vaes,
    ],
  );

  const requestDeleteImage = useCallback((image: ImageOut) => {
    setConfirm({ kind: 'delete-image', image });
  }, []);

  const requestDeleteGeneration = useCallback((generation: GenerationOut) => {
    setConfirm({ kind: 'delete-generation', generation });
  }, []);

  const requestCancelGeneration = useCallback((generation: GenerationOut) => {
    setConfirm({ kind: 'cancel-generation', generation });
  }, []);

  const requestDeleteConversation = useCallback((conversation: ChatConversationSummaryOut) => {
    setConfirm({ kind: 'delete-conversation', conversation });
  }, []);

  const handleConfirm = useCallback(async () => {
    if (!confirm || confirmLoading) return;
    setConfirmLoading(true);
    try {
      if (confirm.kind === 'delete-image') {
        const { image } = confirm;
        if (state.lightboxImage?.id === image.id) openLightbox(null);
        const ok = await deleteImageById(image.id);
        if (ok) {
          notify('success', 'Imagem excluída', 'Ela foi removida da galeria e do histórico.');
        }
      } else if (confirm.kind === 'delete-generation') {
        const { generation } = confirm;
        if (
          state.lightboxImage &&
          generation.images.some((image) => image.id === state.lightboxImage?.id)
        ) {
          openLightbox(null);
        }
        const count = generation.images.length;
        const ok = await deleteGenerationById(generation.id);
        if (ok) {
          notify(
            'success',
            'Geração excluída',
            count === 0
              ? 'O registro foi removido do histórico.'
              : count === 1
                ? 'A geração e sua imagem foram removidas.'
                : `A geração e suas ${count} imagens foram removidas.`,
          );
        }
      } else if (confirm.kind === 'delete-conversation') {
        await chat.deleteConversationById(confirm.conversation.id);
      } else if (confirm.kind === 'heavy-generation') {
        const generation = await submitGeneration(confirm.payload);
        if (generation) revealViewerOnNarrowScreen();
      } else {
        await cancelGeneration(confirm.generation.id);
      }
    } finally {
      setConfirmLoading(false);
      setConfirm(null);
    }
  }, [
    cancelGeneration,
    chat.deleteConversationById,
    confirm,
    confirmLoading,
    deleteGenerationById,
    deleteImageById,
    notify,
    openLightbox,
    revealViewerOnNarrowScreen,
    state.lightboxImage,
    submitGeneration,
  ]);

  const confirmContent = useMemo<ConfirmContent | null>(() => {
    if (!confirm) return null;
    if (confirm.kind === 'delete-image') {
      return {
        title: 'Excluir esta imagem?',
        message: (
          <p>
            A imagem <strong>“{truncate(confirm.image.prompt, 90)}”</strong> será removida
            permanentemente da galeria e do histórico. Essa ação não pode ser desfeita.
          </p>
        ),
        confirmLabel: 'Excluir imagem',
        cancelLabel: 'Manter imagem',
        tone: 'danger',
      };
    }
    if (confirm.kind === 'delete-generation') {
      const count = confirm.generation.images.length;
      return {
        title:
          count > 1
            ? `Excluir esta geração e suas ${count} imagens?`
            : count === 1
              ? 'Excluir esta geração e sua imagem?'
              : 'Excluir esta geração?',
        message: (
          <p>
            O registro de <strong>“{truncate(confirm.generation.prompt, 90)}”</strong> será
            removido do histórico
            {count > 0
              ? count === 1
                ? ' junto com a imagem gerada'
                : ` junto com as ${count} imagens geradas`
              : ''}
            . Essa ação não pode ser desfeita.
          </p>
        ),
        confirmLabel: count > 1 ? `Excluir geração e ${count} imagens` : 'Excluir geração',
        cancelLabel: 'Manter geração',
        tone: 'danger',
      };
    }
    if (confirm.kind === 'delete-conversation') {
      return {
        title: 'Excluir esta conversa?',
        message: (
          <p>
            O histórico do chat <strong>“{truncate(confirm.conversation.title, 80)}”</strong>{' '}
            será removido permanentemente. As imagens geradas continuam na galeria e no
            histórico.
          </p>
        ),
        confirmLabel: 'Excluir conversa',
        cancelLabel: 'Manter conversa',
        tone: 'danger',
      };
    }
    if (confirm.kind === 'heavy-generation') {
      return {
        title: 'Configuração pesada — continuar?',
        message: (
          <p>
            Esta geração está estimada em cerca de{' '}
            <strong>{formatDuration(confirm.estimatedSeconds)}</strong> e pode pressionar a RAM/VRAM
            em sistemas com 6 GB de VRAM / 8 GB de RAM. Para resultados rápidos (≤ 1 min), prefira{' '}
            <strong>512 × 512</strong> com preset <strong>Padrão</strong> ou{' '}
            <strong>Rápida</strong>.
          </p>
        ),
        confirmLabel: 'Gerar mesmo assim',
        cancelLabel: 'Ajustar parâmetros',
        tone: 'primary',
      };
    }
    return {
      title: 'Cancelar esta geração?',
      message: (
        <p>
          A geração de <strong>“{truncate(confirm.generation.prompt, 90)}”</strong> será
          interrompida e não produzirá novas imagens. Imagens já concluídas permanecem no
          histórico.
        </p>
      ),
      confirmLabel: 'Cancelar geração',
      cancelLabel: 'Continuar gerando',
      tone: 'danger',
    };
  }, [confirm]);

  const serverOnline = state.socketStatus === 'online';
  const engineOnline = state.engine?.online === true;

  const chatSettingsSummary = useMemo(() => {
    const limits = state.system?.limits ?? DEFAULT_PROFILE_LIMITS;
    const { width, height } = resolveDimensions(form);
    const selectedModel = state.models.find((model) => model.name === form.model);
    const modelLabel = selectedModel
      ? friendlyModelName(selectedModel)
      : form.model || 'Modelo padrão';
    const style = styleLabel(form.style);
    const totalSteps = form.steps + (form.hiresFix ? form.hiresSteps : 0);
    const estimate = estimateGenerationCost(form, limits).estimatedSeconds;
    const parts = [
      modelLabel,
      `${width}×${height}`,
      `${totalSteps} passos`,
      form.count > 1 ? `${form.count} imagens` : null,
      style !== 'Automático' ? style : null,
      `~${formatDuration(estimate)}`,
    ].filter(Boolean);
    return parts.join(' · ');
  }, [form, state.models, state.system?.limits]);

  return (
    <div className={styles.app}>
      <Header
        engine={state.engine}
        socketStatus={state.socketStatus}
        queue={state.queue}
        checking={healthChecking}
        view={view}
        onViewChange={setView}
        onNewChat={handleNewChat}
        onRefresh={handleRefreshStatus}
      />

      <EngineBanner
        engine={state.engine}
        socketStatus={state.socketStatus}
        healthError={loadErrors.health}
        checking={healthChecking}
        onRetry={handleRefreshStatus}
      />

      <main className={styles.main}>
        {view === 'chat' ? (
        <Chat
          conversations={chat.conversations}
          conversationsLoaded={chat.conversationsLoaded}
          conversationsError={chat.conversationsError}
          activeId={chat.activeId}
          activeConversation={chat.activeConversation}
          loadingConversation={chat.loadingConversation}
          conversationError={chat.conversationError}
          sending={chat.sending}
          sendError={chat.sendError}
          generations={state.generations}
          serverOnline={serverOnline}
          engineOnline={engineOnline}
          settingsSummary={chatSettingsSummary}
          onSelectConversation={chat.selectConversation}
          onNewChat={handleNewChat}
          onSendMessage={handleChatSend}
          onDeleteConversation={requestDeleteConversation}
          onRetryConversations={() => {
            void chat.retryConversations();
          }}
          onOpenImage={openLightbox}
          onCancelGeneration={requestCancelGeneration}
          onAdjustInStudio={handleAdjustChatInStudio}
        />
        ) : (
          <>
          <div className={styles.layout}>
            <div className={styles.composerColumn}>
              <Composer
                form={form}
                onChange={updateForm}
                models={state.models}
                defaultModel={state.defaultModel}
                modelsLoaded={state.modelsLoaded}
                modelsError={loadErrors.models}
                modelsDir={state.modelsDir}
                vaes={state.vaes}
                upscalers={state.upscalers}
                loras={state.loras}
                embeddings={state.embeddings}
                defaultVae={state.defaultVae}
                defaultUpscaler={state.defaultUpscaler}
                engineOnline={engineOnline}
                serverOnline={serverOnline}
                activeJob={state.activeJob}
                submitting={submitting}
                limits={state.system?.limits ?? DEFAULT_PROFILE_LIMITS}
                tempest={state.tempest}
                onGenerate={handleGenerate}
                onRefreshModels={refreshModels}
              />
            </div>

            <div className={styles.viewerColumn} ref={viewerRef} id="viewer-panel">
              <Viewer
                activeJob={state.activeJob}
                selectedImage={state.selectedImage}
                cancelling={cancelling}
                canUpscale={
                  serverOnline && engineOnline && !state.activeJob && state.upscalers.length > 0
                }
                upscaling={submitting}
                onCancel={() => {
                  if (state.activeJob) requestCancelGeneration(state.activeJob);
                }}
                onReuse={handleReuse}
                onImg2Img={handleImg2Img}
                onUpscale={handleUpscale}
                onDelete={requestDeleteImage}
                onOpenLightbox={openLightbox}
                onUseExample={handleUseExample}
              />
            </div>
          </div>

          <Gallery
            images={state.images}
            imagesTotal={state.imagesTotal}
            imagesLoaded={state.imagesLoaded}
            imagesError={loadErrors.images}
            loadingMoreImages={loadingMoreImages}
            onLoadMoreImages={() => void loadMoreImages()}
            onRetryImages={() => {
              void refreshAll();
            }}
            selectedImageId={state.selectedImage?.id ?? null}
            onSelectImage={handleSelectImage}
            onOpenLightbox={openLightbox}
            onDeleteImage={requestDeleteImage}
            generations={state.generations}
            generationsTotal={state.generationsTotal}
            generationsLoaded={state.generationsLoaded}
            generationsError={loadErrors.generations}
            loadingMoreGenerations={loadingMoreGenerations}
            onLoadMoreGenerations={() => void loadMoreGenerations()}
            onRetryGenerations={() => {
              void refreshAll();
            }}
            activeJobId={state.activeJob?.id ?? null}
            cancellingId={cancellingId}
            onCancelGeneration={requestCancelGeneration}
            onDeleteGeneration={requestDeleteGeneration}
            onReuseGeneration={handleReuse}
            onCreateFirst={() => scrollToComposer(true)}
          />
      
          </>
        )}
      </main>

      <footer className={styles.footer}>
        <span>ShadowGenerator · Estúdio local de imagens com ComfyUI e Stable Diffusion 1.5</span>
        <span>Seus prompts, imagens e configurações ficam somente neste computador.</span>
      </footer>

      <Lightbox
        image={state.lightboxImage}
        images={state.images}
        canUpscale={
          serverOnline && engineOnline && !state.activeJob && state.upscalers.length > 0
        }
        upscaling={submitting}
        onClose={() => openLightbox(null)}
        onNavigate={openLightbox}
        onReuse={handleReuse}
        onImg2Img={handleImg2Img}
        onUpscale={handleUpscale}
        onDelete={requestDeleteImage}
      />

      <ConfirmDialog
        open={confirm !== null && confirmContent !== null}
        title={confirmContent?.title ?? ''}
        message={confirmContent?.message ?? ''}
        confirmLabel={confirmContent?.confirmLabel}
        cancelLabel={confirmContent?.cancelLabel}
        tone={confirmContent?.tone}
        loading={confirmLoading}
        onConfirm={() => void handleConfirm()}
        onCancel={() => {
          if (!confirmLoading) setConfirm(null);
        }}
      />

      <Toasts toasts={toasts} onDismiss={dismissToast} />
    </div>
  );
}
