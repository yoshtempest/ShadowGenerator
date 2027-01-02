import { useCallback, useEffect, useRef, useState } from 'react';
import {
  createChatConversation,
  deleteChatConversation,
  errorMessage,
  getChatConversation,
  listChatConversations,
  sendChatMessage,
} from '../lib/api';
import {
  summarizeConversation,
  upsertConversationSummary,
} from '../lib/chat';
import type {
  ChatConversationOut,
  ChatConversationSummaryOut,
  ChatGenerationOptions,
  GenerationOut,
  ToastMessage,
} from '../types';

interface UseChatOptions {
  onGeneration?: (generation: GenerationOut) => void;
  notify?: (kind: ToastMessage['kind'], title: string, message?: string) => void;
}

export interface ChatController {
  conversations: ChatConversationSummaryOut[];
  conversationsLoaded: boolean;
  conversationsError: string | null;
  activeId: string | null;
  activeConversation: ChatConversationOut | null;
  loadingConversation: boolean;
  conversationError: string | null;
  sending: boolean;
  sendError: string | null;
  selectConversation: (id: string) => void;
  startNewChat: () => void;
  retryConversations: () => Promise<void>;
  sendMessage: (message: string, options?: ChatGenerationOptions) => Promise<boolean>;
  deleteConversationById: (id: string) => Promise<boolean>;
}

const CONVERSATIONS_PAGE_SIZE = 50;

export function useChat(options: UseChatOptions = {}): ChatController {
  const [conversations, setConversations] = useState<ChatConversationSummaryOut[]>([]);
  const [conversationsLoaded, setConversationsLoaded] = useState(false);
  const [conversationsError, setConversationsError] = useState<string | null>(null);
  const [activeId, setActiveId] = useState<string | null>(null);
  const [activeConversation, setActiveConversation] = useState<ChatConversationOut | null>(null);
  const [loadingConversation, setLoadingConversation] = useState(false);
  const [conversationError, setConversationError] = useState<string | null>(null);
  const [sending, setSending] = useState(false);
  const [sendError, setSendError] = useState<string | null>(null);

  const activeIdRef = useRef<string | null>(null);
  const activeConversationRef = useRef<ChatConversationOut | null>(null);
  const conversationsRef = useRef<ChatConversationSummaryOut[]>([]);
  const draftRef = useRef(false);
  const sendingRef = useRef(false);
  const loadTokenRef = useRef(0);
  const mountedRef = useRef(true);
  const onGenerationRef = useRef(options.onGeneration);
  const notifyRef = useRef(options.notify);

  activeIdRef.current = activeId;
  activeConversationRef.current = activeConversation;
  conversationsRef.current = conversations;
  onGenerationRef.current = options.onGeneration;
  notifyRef.current = options.notify;

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const loadConversation = useCallback(async (id: string): Promise<void> => {
    const token = ++loadTokenRef.current;
    setLoadingConversation(true);
    setConversationError(null);
    try {
      const conversation = await getChatConversation(id);
      if (!mountedRef.current || loadTokenRef.current !== token) return;
      activeIdRef.current = conversation.id;
      setActiveId(conversation.id);
      setActiveConversation(conversation);
      setConversations((previous) =>
        upsertConversationSummary(previous, summarizeConversation(conversation)),
      );
    } catch (error) {
      if (!mountedRef.current || loadTokenRef.current !== token) return;
      setConversationError(errorMessage(error));
      setActiveConversation(null);
    } finally {
      if (mountedRef.current && loadTokenRef.current === token) {
        setLoadingConversation(false);
      }
    }
  }, []);

  const retryConversations = useCallback(async (): Promise<void> => {
    try {
      const data = await listChatConversations(CONVERSATIONS_PAGE_SIZE, 0);
      if (!mountedRef.current) return;
      setConversations(data.items);
      setConversationsLoaded(true);
      setConversationsError(null);
      if (!draftRef.current && !activeIdRef.current && data.items[0]) {
        await loadConversation(data.items[0].id);
      }
    } catch (error) {
      if (!mountedRef.current) return;
      setConversationsLoaded(true);
      setConversationsError(errorMessage(error));
    }
  }, [loadConversation]);

  useEffect(() => {
    let cancelled = false;
    void (async () => {
      try {
        const data = await listChatConversations(CONVERSATIONS_PAGE_SIZE, 0);
        if (cancelled || !mountedRef.current) return;
        setConversations(data.items);
        setConversationsLoaded(true);
        setConversationsError(null);
        if (!draftRef.current && data.items[0]) {
          await loadConversation(data.items[0].id);
        }
      } catch (error) {
        if (cancelled || !mountedRef.current) return;
        setConversationsLoaded(true);
        setConversationsError(errorMessage(error));
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [loadConversation]);

  const selectConversation = useCallback(
    (id: string): void => {
      draftRef.current = false;
      setSendError(null);
      if (id === activeIdRef.current && activeConversationRef.current) return;
      activeIdRef.current = id;
      setActiveId(id);
      setActiveConversation(null);
      void loadConversation(id);
    },
    [loadConversation],
  );

  const startNewChat = useCallback((): void => {
    loadTokenRef.current += 1;
    draftRef.current = true;
    activeIdRef.current = null;
    setActiveId(null);
    setActiveConversation(null);
    setLoadingConversation(false);
    setConversationError(null);
    setSendError(null);
  }, []);

  const sendMessage = useCallback(
    async (message: string, generation?: ChatGenerationOptions): Promise<boolean> => {
      const cleaned = message.trim();
      if (!cleaned || sendingRef.current) return false;
      sendingRef.current = true;
      setSending(true);
      setSendError(null);
      try {
        let conversationId = activeIdRef.current;
        if (!conversationId) {
          const created = await createChatConversation();
          conversationId = created.id;
          draftRef.current = false;
          activeIdRef.current = created.id;
          setActiveId(created.id);
          const summary = summarizeConversation(created);
          setConversations((previous) => upsertConversationSummary(previous, summary));
        }
        const turn = await sendChatMessage(conversationId, cleaned, generation);
        if (!mountedRef.current) return false;
        activeIdRef.current = turn.conversation.id;
        setActiveId(turn.conversation.id);
        setActiveConversation(turn.conversation);
        setConversations((previous) =>
          upsertConversationSummary(previous, summarizeConversation(turn.conversation)),
        );
        if (turn.generation) onGenerationRef.current?.(turn.generation);
        return true;
      } catch (error) {
        if (mountedRef.current) setSendError(errorMessage(error));
        return false;
      } finally {
        sendingRef.current = false;
        if (mountedRef.current) setSending(false);
      }
    },
    [],
  );

  const deleteConversationById = useCallback(
    async (id: string): Promise<boolean> => {
      try {
        await deleteChatConversation(id);
        if (!mountedRef.current) return true;
        const remaining = conversationsRef.current.filter((item) => item.id !== id);
        conversationsRef.current = remaining;
        setConversations(remaining);
        if (activeIdRef.current === id) {
          loadTokenRef.current += 1;
          setActiveConversation(null);
          setConversationError(null);
          setSendError(null);
          if (remaining[0]) {
            activeIdRef.current = remaining[0].id;
            setActiveId(remaining[0].id);
            void loadConversation(remaining[0].id);
          } else {
            draftRef.current = true;
            activeIdRef.current = null;
            setActiveId(null);
          }
        }
        notifyRef.current?.(
          'success',
          'Conversa excluída',
          'O histórico do chat foi removido; as imagens continuam na galeria.',
        );
        return true;
      } catch (error) {
        notifyRef.current?.(
          'error',
          'Não foi possível excluir a conversa',
          errorMessage(error),
        );
        return false;
      }
    },
    [loadConversation],
  );

  return {
    conversations,
    conversationsLoaded,
    conversationsError,
    activeId,
    activeConversation,
    loadingConversation,
    conversationError,
    sending,
    sendError,
    selectConversation,
    startNewChat,
    retryConversations,
    sendMessage,
    deleteConversationById,
  };
}
