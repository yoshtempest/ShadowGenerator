import type {
  ChatConversationListOut,
  ChatConversationOut,
  ChatGenerationOptions,
  ChatTurnOut,
  GenerationListOut,
  GenerationOut,
  GenerationRequest,
  HealthResponse,
  ImageListOut,
  ModelListOut,
  PromptResearchOut,
  UpscaleImageRequest,
} from '../types';

export class ApiError extends Error {
  readonly status: number;

  constructor(message: string, status: number) {
    super(message);
    this.name = 'ApiError';
    this.status = status;
  }
}

async function extractErrorDetail(response: Response): Promise<string> {
  try {
    const body: unknown = await response.json();
    if (typeof body === 'object' && body !== null && 'detail' in body) {
      const detail = (body as { detail: unknown }).detail;
      if (typeof detail === 'string' && detail.trim()) return detail;
      if (Array.isArray(detail)) {
        const messages = detail
          .map((item) =>
            typeof item === 'object' && item !== null && 'msg' in item
              ? String((item as { msg: unknown }).msg)
              : '',
          )
          .filter(Boolean);
        if (messages.length > 0) return messages.join('; ');
      }
    }
  } catch {
    // Resposta não-JSON: usa a mensagem genérica abaixo.
  }
  if (response.status === 502 || response.status === 503 || response.status === 504) {
    return 'O servidor local está temporariamente indisponível. Tente novamente em instantes.';
  }
  return `O servidor respondeu com erro ${response.status}.`;
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  let response: Response;
  try {
    response = await fetch(path, {
      cache: 'no-store',
      ...init,
      headers: {
        Accept: 'application/json',
        ...(init.body ? { 'Content-Type': 'application/json' } : {}),
        ...init.headers,
      },
    });
  } catch {
    throw new ApiError(
      'Não foi possível conectar ao servidor local do ShadowGenerator. Verifique se o backend está em execução.',
      0,
    );
  }

  if (!response.ok) {
    throw new ApiError(await extractErrorDetail(response), response.status);
  }

  if (response.status === 204) {
    return undefined as T;
  }

  try {
    return (await response.json()) as T;
  } catch {
    throw new ApiError('O servidor enviou uma resposta inválida.', response.status);
  }
}

export function getHealth(): Promise<HealthResponse> {
  return request<HealthResponse>('/api/health');
}

export function getModels(): Promise<ModelListOut> {
  return request<ModelListOut>('/api/models');
}

export function listImages(limit: number, offset = 0): Promise<ImageListOut> {
  return request<ImageListOut>(`/api/images?limit=${limit}&offset=${offset}`);
}

export function listGenerations(limit: number, offset = 0): Promise<GenerationListOut> {
  return request<GenerationListOut>(`/api/generations?limit=${limit}&offset=${offset}`);
}

export function getGeneration(id: string): Promise<GenerationOut> {
  return request<GenerationOut>(`/api/generations/${encodeURIComponent(id)}`);
}

export function createGeneration(payload: GenerationRequest): Promise<GenerationOut> {
  return request<GenerationOut>('/api/generations', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export function cancelGeneration(id: string): Promise<GenerationOut> {
  return request<GenerationOut>(`/api/generations/${encodeURIComponent(id)}/cancel`, {
    method: 'POST',
  });
}

export function deleteGeneration(id: string): Promise<void> {
  return request<void>(`/api/generations/${encodeURIComponent(id)}`, { method: 'DELETE' });
}

export function deleteImage(id: string): Promise<void> {
  return request<void>(`/api/images/${encodeURIComponent(id)}`, { method: 'DELETE' });
}

export function upscaleImage(
  id: string,
  payload: UpscaleImageRequest = {},
): Promise<GenerationOut> {
  return request<GenerationOut>(`/api/images/${encodeURIComponent(id)}/upscale`, {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}

export function researchPrompt(payload: {
  prompt: string;
  style?: string;
  language?: string;
}): Promise<PromptResearchOut> {
  return request<PromptResearchOut>('/api/prompts/research', {
    method: 'POST',
    body: JSON.stringify(payload),
  });
}


export function listChatConversations(
  limit = 30,
  offset = 0,
): Promise<ChatConversationListOut> {
  return request<ChatConversationListOut>(
    `/api/chat/conversations?limit=${limit}&offset=${offset}`,
  );
}

export function createChatConversation(title?: string): Promise<ChatConversationOut> {
  return request<ChatConversationOut>('/api/chat/conversations', {
    method: 'POST',
    body: JSON.stringify(title ? { title } : {}),
  });
}

export function getChatConversation(id: string): Promise<ChatConversationOut> {
  return request<ChatConversationOut>(`/api/chat/conversations/${encodeURIComponent(id)}`);
}

export function deleteChatConversation(id: string): Promise<void> {
  return request<void>(`/api/chat/conversations/${encodeURIComponent(id)}`, {
    method: 'DELETE',
  });
}

export function sendChatMessage(
  conversationId: string,
  message: string,
  generation?: ChatGenerationOptions,
): Promise<ChatTurnOut> {
  return request<ChatTurnOut>(
    `/api/chat/conversations/${encodeURIComponent(conversationId)}/messages`,
    {
      method: 'POST',
      body: JSON.stringify({ message, ...(generation ? { generation } : {}) }),
    },
  );
}

export function errorMessage(error: unknown): string {
  if (error instanceof ApiError || error instanceof Error) return error.message;
  return 'Ocorreu um erro inesperado. Tente novamente.';
}
