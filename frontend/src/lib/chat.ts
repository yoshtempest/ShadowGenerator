import type {
  ChatConversationOut,
  ChatConversationSummaryOut,
  ChatGenerationOptions,
  ChatMessageOut,
  GenerationOut,
  GenerationRequest,
} from '../types';

/** Remove os campos de prompt e fixa o chat em txt2img, mantendo o restante das opções. */
export function chatOptionsFromRequest(request: GenerationRequest): ChatGenerationOptions {
  const {
    prompt: _prompt,
    source_image_id: _sourceImageId,
    denoise: _denoise,
    ...rest
  } = request;
  return {
    ...rest,
    mode: 'txt2img',
  };
}

export function summarizeConversation(
  conversation: ChatConversationOut,
): ChatConversationSummaryOut {
  return {
    id: conversation.id,
    title: conversation.title,
    preview: conversation.preview,
    message_count: conversation.message_count,
    current_prompt: conversation.current_prompt,
    created_at: conversation.created_at,
    updated_at: conversation.updated_at,
  };
}

/** Mantém a lista de conversas em ordem de atualização decrescente e sem duplicatas. */
export function upsertConversationSummary(
  conversations: ChatConversationSummaryOut[],
  summary: ChatConversationSummaryOut,
): ChatConversationSummaryOut[] {
  const withoutCurrent = conversations.filter((item) => item.id !== summary.id);
  return [summary, ...withoutCurrent].sort((a, b) => {
    const timeA = Date.parse(a.updated_at);
    const timeB = Date.parse(b.updated_at);
    const diff = (Number.isFinite(timeB) ? timeB : 0) - (Number.isFinite(timeA) ? timeA : 0);
    if (diff !== 0) return diff;
    return b.id.localeCompare(a.id);
  });
}

/** Prefere o estado ao vivo da geração (WebSocket) ao snapshot salvo na mensagem. */
export function resolveMessageGeneration(
  message: Pick<ChatMessageOut, 'generation_id' | 'generation'>,
  generations: GenerationOut[],
): GenerationOut | null {
  if (message.generation_id) {
    const live = generations.find((item) => item.id === message.generation_id);
    if (live) return live;
  }
  return message.generation ?? null;
}

export function messagePromptText(message: ChatMessageOut): string | null {
  const raw = message.meta?.effective_prompt;
  if (typeof raw !== 'string') return null;
  const cleaned = raw.trim();
  return cleaned || null;
}

export function messageIntent(message: ChatMessageOut): string {
  const raw = message.meta?.intent;
  return typeof raw === 'string' ? raw : '';
}

/** Intents que não alteram a cena não precisam exibir o bloco de prompt em uso. */
export function shouldShowPromptBox(message: ChatMessageOut): boolean {
  if (message.role !== 'assistant') return false;
  const intent = messageIntent(message);
  if (
    intent === 'help' ||
    intent === 'context' ||
    intent === 'undo_empty' ||
    intent === 'new_scene_pending' ||
    intent === 'remove_empty'
  ) {
    return false;
  }
  return Boolean(messagePromptText(message));
}
