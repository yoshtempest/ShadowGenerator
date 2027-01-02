import { describe, expect, it } from 'vitest';
import type {
  ChatConversationOut,
  ChatConversationSummaryOut,
  ChatMessageOut,
  GenerationOut,
  GenerationRequest,
} from '../types';
import {
  chatOptionsFromRequest,
  messageIntent,
  messagePromptText,
  resolveMessageGeneration,
  shouldShowPromptBox,
  summarizeConversation,
  upsertConversationSummary,
} from './chat';

function makeSummary(id: string, updatedAt: string): ChatConversationSummaryOut {
  return {
    id,
    title: `Conversa ${id}`,
    preview: 'prévia',
    message_count: 2,
    current_prompt: 'a cat',
    created_at: '2026-03-10T10:00:00Z',
    updated_at: updatedAt,
  };
}

function makeMessage(overrides: Partial<ChatMessageOut> = {}): ChatMessageOut {
  return {
    id: 'msg-1',
    conversation_id: 'conv-1',
    role: 'assistant',
    content: 'Pronto.',
    position: 1,
    generation_id: null,
    generation: null,
    meta: {},
    created_at: '2026-03-10T10:00:00Z',
    ...overrides,
  };
}

describe('chatOptionsFromRequest', () => {
  it('remove prompt e dados de img2img e força txt2img', () => {
    const request: GenerationRequest = {
      prompt: 'um gato',
      negative_prompt: 'borrado',
      width: 512,
      height: 768,
      count: 2,
      seed: 42,
      steps: 20,
      cfg: 7,
      mode: 'img2img',
      source_image_id: 'img-1',
      denoise: 0.4,
      style: 'anime',
      loras: [{ name: 'lora.safetensors', strength_model: 0.8, strength_clip: 0.8 }],
    };
    const options = chatOptionsFromRequest(request);
    expect(options).not.toHaveProperty('prompt');
    expect(options).not.toHaveProperty('source_image_id');
    expect(options).not.toHaveProperty('denoise');
    expect(options.mode).toBe('txt2img');
    expect(options.width).toBe(512);
    expect(options.height).toBe(768);
    expect(options.count).toBe(2);
    expect(options.seed).toBe(42);
    expect(options.style).toBe('anime');
    expect(options.loras).toHaveLength(1);
    expect(options.negative_prompt).toBe('borrado');
  });
});

describe('upsertConversationSummary', () => {
  it('atualiza uma conversa existente e mantém a mais recente primeiro', () => {
    const first = makeSummary('a', '2026-03-10T10:00:00Z');
    const second = makeSummary('b', '2026-03-10T11:00:00Z');
    const list = [first, second];
    const updated = { ...first, preview: 'nova prévia', updated_at: '2026-03-10T12:00:00Z' };
    const next = upsertConversationSummary(list, updated);
    expect(next.map((item) => item.id)).toEqual(['a', 'b']);
    expect(next[0]?.preview).toBe('nova prévia');
    expect(next).toHaveLength(2);
  });

  it('adiciona conversa nova no topo', () => {
    const first = makeSummary('a', '2026-03-10T10:00:00Z');
    const created = makeSummary('b', '2026-03-10T09:00:00Z');
    const next = upsertConversationSummary([first], created);
    expect(next[0]?.id).toBe('a');
    expect(next[1]?.id).toBe('b');
  });
});

describe('resolveMessageGeneration', () => {
  it('usa a geração ao vivo quando disponível', () => {
    const saved = { id: 'gen-1', status: 'queued' } as GenerationOut;
    const live = { id: 'gen-1', status: 'completed' } as GenerationOut;
    const message = makeMessage({ generation_id: 'gen-1', generation: saved });
    expect(resolveMessageGeneration(message, [live])?.status).toBe('completed');
    expect(resolveMessageGeneration(message, [])?.status).toBe('queued');
    expect(resolveMessageGeneration(makeMessage(), [live])).toBeNull();
  });
});

describe('helpers de mensagem do bot', () => {
  it('extrai prompt e intent com segurança', () => {
    const message = makeMessage({
      meta: { intent: 'add', effective_prompt: 'a warrior, red hat' },
    });
    expect(messageIntent(message)).toBe('add');
    expect(messagePromptText(message)).toBe('a warrior, red hat');
    expect(shouldShowPromptBox(message)).toBe(true);
    expect(shouldShowPromptBox(message)).toBe(true);
    expect(shouldShowPromptBox(makeMessage({ meta: { intent: 'help', effective_prompt: 'x' } }))).toBe(
      false,
    );
    expect(shouldShowPromptBox(makeMessage({ role: 'user', meta: { effective_prompt: 'x' } }))).toBe(
      false,
    );
    expect(messagePromptText(makeMessage({ meta: { effective_prompt: '   ' } }))).toBeNull();
  });

  it('resume a conversa para a lista lateral', () => {
    const conversation: ChatConversationOut = {
      ...makeSummary('a', '2026-03-10T10:00:00Z'),
      state: { current_prompt: 'a cat' },
      messages: [],
    };
    expect(summarizeConversation(conversation)).toEqual({
      id: 'a',
      title: 'Conversa a',
      preview: 'prévia',
      message_count: 2,
      current_prompt: 'a cat',
      created_at: '2026-03-10T10:00:00Z',
      updated_at: '2026-03-10T10:00:00Z',
    });
  });
});
