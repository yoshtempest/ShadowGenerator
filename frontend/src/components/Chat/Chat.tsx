import {
  useCallback,
  useEffect,
  useRef,
  useState,
  type FormEvent,
  type KeyboardEvent,
} from 'react';
import {
  messageIntent,
  messagePromptText,
  resolveMessageGeneration,
  shouldShowPromptBox,
} from '../../lib/chat';
import { LIMITS, STAGE_HINTS, STAGE_LABELS, STATUS_LABELS } from '../../lib/constants';
import { formatPercent, formatRelativeTime, truncate } from '../../lib/format';
import type {
  ChatConversationOut,
  ChatConversationSummaryOut,
  ChatMessageOut,
  GenerationOut,
  ImageOut,
} from '../../types';
import {
  AlertTriangleIcon,
  ArrowUpIcon,
  ImageIcon,
  MessageSquareIcon,
  PlusIcon,
  SlidersIcon,
  SparklesIcon,
  TrashIcon,
} from '../Icons';
import styles from './Chat.module.css';

interface ChatProps {
  conversations: ChatConversationSummaryOut[];
  conversationsLoaded: boolean;
  conversationsError: string | null;
  activeId: string | null;
  activeConversation: ChatConversationOut | null;
  loadingConversation: boolean;
  conversationError: string | null;
  sending: boolean;
  sendError: string | null;
  generations: GenerationOut[];
  serverOnline: boolean;
  engineOnline: boolean;
  settingsSummary: string;
  onSelectConversation: (id: string) => void;
  onNewChat: () => void;
  onSendMessage: (message: string) => Promise<boolean>;
  onDeleteConversation: (conversation: ChatConversationSummaryOut) => void;
  onRetryConversations: () => void;
  onOpenImage: (image: ImageOut) => void;
  onCancelGeneration: (generation: GenerationOut) => void;
  onAdjustInStudio: () => void;
}

const SUGGESTIONS: ReadonlyArray<{ label: string; prompt: string }> = [
  {
    label: 'Guerreiro dourado',
    prompt: 'Um guerreiro medieval com armadura dourada e espada flamejante',
  },
  {
    label: 'Cidade neon',
    prompt: 'Uma cidade futurista de neon sob chuva à noite',
  },
  {
    label: 'Gato na biblioteca',
    prompt: 'Um gato preto dormindo em uma biblioteca antiga',
  },
];

const HIDDEN_PROMPT_INTENTS = new Set(['help', 'context', 'undo_empty', 'new_scene_pending']);

function ChatPromptBox({ prompt }: { prompt: string }) {
  const [copied, setCopied] = useState(false);

  const handleCopy = useCallback(() => {
    void (async () => {
      try {
        await navigator.clipboard.writeText(prompt);
        setCopied(true);
        window.setTimeout(() => setCopied(false), 1600);
      } catch {
        setCopied(false);
      }
    })();
  }, [prompt]);

  return (
    <div className={styles.promptBox}>
      <div className={styles.promptHeader}>
        <span className={styles.promptLabel}>Prompt da cena</span>
        <button type="button" className={styles.copyButton} onClick={handleCopy}>
          {copied ? 'Copiado!' : 'Copiar'}
        </button>
      </div>
      <code className={styles.promptText}>{prompt}</code>
    </div>
  );
}

function ChatGenerationCard({
  generation,
  onOpenImage,
  onCancelGeneration,
}: {
  generation: GenerationOut;
  onOpenImage: (image: ImageOut) => void;
  onCancelGeneration: (generation: GenerationOut) => void;
}) {
  const active = generation.status === 'queued' || generation.status === 'running';
  const statusLabel = STATUS_LABELS[generation.status] ?? generation.status;
  const progress = active
    ? Math.max(2, Math.min(99, generation.progress))
    : generation.status === 'completed'
      ? 100
      : 0;
  const stageLabel =
    generation.stage_label ||
    (generation.stage ? (STAGE_LABELS[generation.stage] ?? generation.stage) : '');
  const stageHint = generation.stage ? STAGE_HINTS[generation.stage] : undefined;

  return (
    <section className={styles.generationCard} data-status={generation.status}>
      <div className={styles.generationHeader}>
        <span className={styles.generationStatus} data-status={generation.status}>
          <span className={styles.statusDot} aria-hidden="true" />
          {statusLabel}
          {generation.status === 'queued' && generation.queue_position
            ? ` · posição ${generation.queue_position}`
            : ''}
        </span>
        <div className={styles.generationHeaderRight}>
          {active && (
            <span className={styles.generationProgressText}>
              {stageLabel} · {formatPercent(progress)}
            </span>
          )}
          {!active && generation.status === 'completed' && (
            <span className={styles.generationMeta}>
              {generation.images.length === 1
                ? '1 imagem'
                : `${generation.images.length} imagens`}{' '}
              · {generation.model}
            </span>
          )}
          {active && (
            <button
              type="button"
              className={styles.cancelGeneration}
              onClick={() => onCancelGeneration(generation)}
            >
              Cancelar
            </button>
          )}
        </div>
      </div>

      {active && (
        <div
          className={styles.progressTrack}
          role="progressbar"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={Math.round(progress)}
          aria-label="Progresso da geração do chat"
        >
          <span className={styles.progressFill} style={{ width: `${progress}%` }} />
        </div>
      )}

      {generation.error && (
        <p className={styles.generationError}>
          <AlertTriangleIcon width={15} height={15} />
          {generation.error}
        </p>
      )}

      {active && (
        <p className={styles.generationHint}>
          <span className={styles.spinner} aria-hidden="true" />
          {generation.status === 'queued'
            ? 'Aguardando a vez na fila do ComfyUI…'
            : (stageHint ?? 'Gerando a imagem no ComfyUI…')}
        </p>
      )}

      {generation.images.length > 0 && (
        <div className={styles.generationImages}>
          {generation.images.map((image) => (
            <figure className={styles.imageTile} key={image.id}>
              <button
                type="button"
                className={styles.imageButton}
                onClick={() => onOpenImage(image)}
                title="Abrir imagem em tela cheia"
              >
                <img
                  src={image.thumbnail_url}
                  alt={truncate(image.original_prompt || generation.original_prompt, 120)}
                  loading="lazy"
                />
              </button>
              <figcaption className={styles.imageFooter}>
                <span>
                  {image.width}×{image.height} · seed {image.seed}
                </span>
                <a
                  className={styles.imageDownload}
                  href={image.download_url}
                  download
                  title="Baixar PNG com metadados"
                >
                  Baixar
                </a>
              </figcaption>
            </figure>
          ))}
        </div>
      )}
    </section>
  );
}

function ChatMessageBubble({
  message,
  generations,
  onOpenImage,
  onCancelGeneration,
}: {
  message: ChatMessageOut;
  generations: GenerationOut[];
  onOpenImage: (image: ImageOut) => void;
  onCancelGeneration: (generation: GenerationOut) => void;
}) {
  const isUser = message.role === 'user';
  const intent = messageIntent(message);
  const promptText = messagePromptText(message);
  const showPrompt =
    shouldShowPromptBox(message) &&
    !HIDDEN_PROMPT_INTENTS.has(intent) &&
    promptText !== null;
  const generation = message.generation_id
    ? resolveMessageGeneration(message, generations)
    : null;

  return (
    <article
      className={`${styles.message} ${isUser ? styles.messageUser : styles.messageAssistant}`}
    >
      <div className={styles.messageMeta}>
        <span className={styles.sender}>
          {isUser ? (
            'Você'
          ) : (
            <>
              <SparklesIcon width={13} height={13} />
              Bot local
            </>
          )}
        </span>
        <time className={styles.messageTime} dateTime={message.created_at}>
          {formatRelativeTime(message.created_at)}
        </time>
      </div>
      <div className={styles.bubble}>
        <p className={styles.messageContent}>{message.content}</p>
        {showPrompt && promptText && <ChatPromptBox prompt={promptText} />}
        {message.generation_id &&
          (generation ? (
            <ChatGenerationCard
              generation={generation}
              onOpenImage={onOpenImage}
              onCancelGeneration={onCancelGeneration}
            />
          ) : (
            <p className={styles.generationUnavailable}>
              <ImageIcon width={15} height={15} />
              A geração desta resposta não está mais disponível.
            </p>
          ))}
      </div>
    </article>
  );
}

export function Chat({
  conversations,
  conversationsLoaded,
  conversationsError,
  activeId,
  activeConversation,
  loadingConversation,
  conversationError,
  sending,
  sendError,
  generations,
  serverOnline,
  engineOnline,
  settingsSummary,
  onSelectConversation,
  onNewChat,
  onSendMessage,
  onDeleteConversation,
  onRetryConversations,
  onOpenImage,
  onCancelGeneration,
  onAdjustInStudio,
}: ChatProps) {
  const [draft, setDraft] = useState('');
  const inputRef = useRef<HTMLTextAreaElement>(null);
  const messagesRef = useRef<HTMLDivElement>(null);

  const messageCount = activeConversation?.messages.length ?? 0;

  useEffect(() => {
    setDraft('');
    const timer = window.setTimeout(() => {
      inputRef.current?.focus({ preventScroll: true });
    }, 40);
    return () => window.clearTimeout(timer);
  }, [activeId]);

  useEffect(() => {
    const container = messagesRef.current;
    if (!container) return;
    container.scrollTop = container.scrollHeight;
  }, [messageCount, activeConversation?.id, sending]);

  const canSend = serverOnline && !sending && draft.trim().length > 0;

  const submit = useCallback(async () => {
    const cleaned = draft.trim();
    if (!cleaned || sending || !serverOnline) return;
    const ok = await onSendMessage(cleaned);
    if (ok) setDraft('');
  }, [draft, onSendMessage, sending, serverOnline]);

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    void submit();
  };

  const handleKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      void submit();
    }
  };

  const handleSuggestion = (prompt: string) => {
    setDraft(prompt);
    window.setTimeout(() => inputRef.current?.focus(), 0);
  };

  const contextPrompt =
    activeConversation?.current_prompt || activeConversation?.state?.current_prompt;
  const currentPrompt =
    typeof contextPrompt === 'string' && contextPrompt.trim() ? contextPrompt.trim() : '';

  return (
    <section className={styles.chat} aria-label="Chat criativo">
      <aside className={styles.sidebar} aria-label="Conversas do chat">
        <div className={styles.sidebarHeader}>
          <div>
            <p className={styles.eyebrow}>Memória entre mensagens</p>
            <h2 className={styles.sidebarTitle}>Conversas</h2>
          </div>
          <button
            type="button"
            className={styles.newChatButton}
            onClick={onNewChat}
            title="Começar uma nova conversa"
          >
            <PlusIcon width={16} height={16} />
            Novo chat
          </button>
        </div>

        {conversationsError && (
          <div className={styles.inlineAlert} role="alert">
            <span>{conversationsError}</span>
            <button type="button" className={styles.linkButton} onClick={onRetryConversations}>
              Tentar novamente
            </button>
          </div>
        )}

        {!conversationsLoaded && !conversationsError && (
          <div className={styles.sidebarLoading}>
            <span className={styles.spinner} aria-hidden="true" />
            Carregando conversas…
          </div>
        )}

        {conversationsLoaded && conversations.length === 0 && !conversationsError && (
          <div className={styles.sidebarEmpty}>
            <MessageSquareIcon width={22} height={22} />
            <p>Nenhuma conversa ainda.</p>
            <p className={styles.sidebarEmptyHint}>
              Envie a primeira mensagem para começar.
            </p>
          </div>
        )}

        {conversations.length > 0 && (
          <ul className={styles.conversationList}>
            {conversations.map((conversation) => {
              const active = conversation.id === activeId;
              return (
                <li className={styles.conversationRow} key={conversation.id}>
                  <button
                    type="button"
                    className={styles.conversationItem}
                    data-active={active || undefined}
                    aria-current={active ? 'true' : undefined}
                    onClick={() => onSelectConversation(conversation.id)}
                  >
                    <span className={styles.conversationTitle}>{conversation.title}</span>
                    <span className={styles.conversationPreview}>
                      {conversation.preview || 'Conversa sem mensagens'}
                    </span>
                    <span className={styles.conversationMeta}>
                      {conversation.message_count === 1
                        ? '1 mensagem'
                        : `${conversation.message_count} mensagens`}
                      {' · '}
                      {formatRelativeTime(conversation.updated_at)}
                    </span>
                  </button>
                  <button
                    type="button"
                    className={styles.deleteConversation}
                    onClick={() => onDeleteConversation(conversation)}
                    aria-label={`Excluir conversa ${conversation.title}`}
                    title="Excluir conversa"
                  >
                    <TrashIcon width={14} height={14} />
                  </button>
                </li>
              );
            })}
          </ul>
        )}
      </aside>

      <div className={styles.panel}>
        <header className={styles.panelHeader}>
          <div className={styles.panelHeading}>
            <p className={styles.eyebrow}>
              {activeConversation ? 'Conversa ativa' : 'Nova conversa'}
            </p>
            <h1 className={styles.title}>{activeConversation?.title ?? 'Novo chat'}</h1>
            <p className={styles.settingsSummary} title={settingsSummary}>
              <SlidersIcon width={14} height={14} />
              <span>{settingsSummary}</span>
            </p>
          </div>
          <div className={styles.headerActions}>
            <button
              type="button"
              className={styles.ghostButton}
              onClick={onAdjustInStudio}
              title="Abrir o Estúdio para ajustar modelo, estilo, resolução e qualidade"
            >
              <SlidersIcon width={15} height={15} />
              Ajustar no Estúdio
            </button>
            <button
              type="button"
              className={styles.newChatButton}
              onClick={onNewChat}
              title="Começar uma nova conversa"
            >
              <PlusIcon width={16} height={16} />
              Novo chat
            </button>
          </div>
        </header>

        {currentPrompt && (
          <div className={styles.contextBar}>
            <span className={styles.contextLabel}>Cena atual</span>
            <span className={styles.contextPrompt} title={currentPrompt}>
              {currentPrompt}
            </span>
          </div>
        )}

        <div
          className={styles.messages}
          ref={messagesRef}
          role="log"
          aria-live="polite"
          aria-label="Mensagens da conversa"
        >
          {loadingConversation && (
            <div className={styles.panelState}>
              <span className={styles.spinner} aria-hidden="true" />
              Carregando conversa…
            </div>
          )}

          {conversationError && !loadingConversation && (
            <div className={styles.panelError} role="alert">
              <AlertTriangleIcon width={18} height={18} />
              <span>{conversationError}</span>
              {activeId && (
                <button
                  type="button"
                  className={styles.linkButton}
                  onClick={() => onSelectConversation(activeId)}
                >
                  Tentar novamente
                </button>
              )}
            </div>
          )}

          {!loadingConversation && !conversationError && !activeConversation && (
            <div className={styles.welcome}>
              <span className={styles.welcomeIcon} aria-hidden="true">
                <SparklesIcon width={26} height={26} />
              </span>
              <h2>Converse para criar e evoluir suas imagens</h2>
              <p>
                O bot local lembra do contexto desta conversa: descreva uma cena e depois peça
                ajustes como <strong>“adicione um chapéu vermelho”</strong>,{' '}
                <strong>“mude o fundo para uma floresta”</strong> ou{' '}
                <strong>“outra versão”</strong> sem repetir a descrição inteira.
              </p>
              <div className={styles.suggestions}>
                {SUGGESTIONS.map((suggestion) => (
                  <button
                    key={suggestion.label}
                    type="button"
                    className={styles.suggestionChip}
                    onClick={() => handleSuggestion(suggestion.prompt)}
                  >
                    {suggestion.label}
                  </button>
                ))}
              </div>
              <p className={styles.welcomeHint}>
                Digite <code>/ajuda</code> para ver os comandos, <code>/contexto</code> para
                consultar o que o bot lembra e <code>/desfazer</code> para voltar uma alteração.
              </p>
            </div>
          )}

          {!loadingConversation &&
            activeConversation &&
            activeConversation.messages.map((message) => (
              <ChatMessageBubble
                key={message.id}
                message={message}
                generations={generations}
                onOpenImage={onOpenImage}
                onCancelGeneration={onCancelGeneration}
              />
            ))}

          {sending && (
            <div className={styles.typing} role="status">
              <span className={styles.spinner} aria-hidden="true" />
              O bot está pensando na cena…
            </div>
          )}
        </div>

        {sendError && (
          <div className={styles.sendError} role="alert">
            <AlertTriangleIcon width={16} height={16} />
            <span>{sendError}</span>
          </div>
        )}

        <form className={styles.composer} onSubmit={handleSubmit}>
          {!serverOnline && (
            <div className={styles.composerNotice} role="status">
              <AlertTriangleIcon width={15} height={15} />
              Sem conexão com o servidor local. Reconectando…
            </div>
          )}
          {serverOnline && !engineOnline && (
            <div className={styles.composerNotice} role="status">
              <AlertTriangleIcon width={15} height={15} />
              ComfyUI offline: o bot responde e mantém o contexto, mas não gera imagens agora.
            </div>
          )}
          <div className={styles.inputRow}>
            <textarea
              ref={inputRef}
              className={styles.textarea}
              value={draft}
              onChange={(event) =>
                setDraft(event.target.value.slice(0, LIMITS.maxChatMessageLength))
              }
              onKeyDown={handleKeyDown}
              placeholder="Descreva a cena ou peça um ajuste… Ex.: adicione um chapéu vermelho"
              rows={2}
              disabled={!serverOnline || sending}
              maxLength={LIMITS.maxChatMessageLength}
              aria-label="Mensagem para o bot do chat"
            />
            <button
              type="submit"
              className={styles.sendButton}
              disabled={!canSend}
              title="Enviar mensagem (Enter)"
            >
              {sending ? (
                <span className={styles.spinner} aria-hidden="true" />
              ) : (
                <ArrowUpIcon width={18} height={18} />
              )}
              <span>{sending ? 'Enviando…' : 'Enviar'}</span>
            </button>
          </div>
          <div className={styles.composerFooter}>
            <span>
              Enter envia · Shift+Enter quebra linha · /ajuda mostra os comandos
            </span>
            <span>
              {draft.length}/{LIMITS.maxChatMessageLength}
            </span>
          </div>
        </form>
      </div>
    </section>
  );
}
