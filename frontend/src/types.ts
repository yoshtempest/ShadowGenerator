/** Tipos espelhando os schemas públicos da API do ShadowGenerator. */

export type GenerationStatus = 'queued' | 'running' | 'completed' | 'failed' | 'cancelled';

export interface ImageOut {
  id: string;
  generation_id: string;
  position: number;
  seed: number;
  width: number;
  height: number;
  file_size: number;
  created_at: string;
  prompt: string;
  negative_prompt: string;
  model: string;
  mode: string;
  steps: number;
  cfg: number;
  sampler: string;
  scheduler: string;
  url: string;
  thumbnail_url: string;
  download_url: string;
}

export interface GenerationOut {
  id: string;
  status: GenerationStatus;
  mode: string;
  prompt: string;
  negative_prompt: string;
  model: string;
  width: number;
  height: number;
  count: number;
  seed: number;
  steps: number;
  cfg: number;
  sampler: string;
  scheduler: string;
  progress: number;
  current_step: number;
  total_steps: number;
  current_image: number;
  queue_position: number | null;
  error: string | null;
  created_at: string;
  started_at: string | null;
  completed_at: string | null;
  images: ImageOut[];
}

export interface ModelInfo {
  name: string;
  display_name: string;
  family: string;
  supported: boolean;
  reason: string | null;
  size_bytes: number;
  is_default: boolean;
}

export interface ModelListOut {
  models: ModelInfo[];
  default_model: string | null;
  models_dir: string;
  supported_families: string[];
}

export interface EngineStatus {
  online: boolean;
  url: string;
  version: string | null;
  device_name: string | null;
  vram_total_mb: number | null;
  vram_free_mb: number | null;
  error: string | null;
  checked_at: string;
}

export interface QueueStats {
  queued: number;
  running: number;
}

export interface HealthResponse {
  status: string;
  name: string;
  version: string;
  engine: EngineStatus;
  queue: QueueStats;
}

export interface ImageListOut {
  items: ImageOut[];
  total: number;
  limit: number;
  offset: number;
}

export interface GenerationListOut {
  items: GenerationOut[];
  total: number;
  limit: number;
  offset: number;
}

export interface GenerationRequest {
  prompt: string;
  negative_prompt: string;
  model?: string;
  width: number;
  height: number;
  count: number;
  seed: number;
  steps: number;
  cfg: number;
  mode: 'txt2img';
}

export interface ProgressEventData {
  id: string;
  status: GenerationStatus;
  progress: number;
  current_step: number;
  current_image: number;
  total_steps: number;
}

/** Eventos enviados pelo WebSocket `/ws`. */
export type StudioEvent =
  | { type: 'hello'; data: { version: string } }
  | { type: 'heartbeat'; data: { ts: string } }
  | { type: 'generation.created'; data: { generation: GenerationOut } }
  | { type: 'generation.updated'; data: { generation: GenerationOut } }
  | { type: 'generation.progress'; data: ProgressEventData }
  | { type: 'generation.deleted'; data: { id: string; image_ids: string[] } }
  | { type: 'image.created'; data: { image: ImageOut } }
  | { type: 'image.deleted'; data: { id: string; generation_id: string } }
  | { type: 'engine.status'; data: { engine: EngineStatus } }
  | { type: 'queue.updated'; data: QueueStats };

export type SocketStatus = 'connecting' | 'online' | 'offline';

export interface ToastMessage {
  id: number;
  kind: 'success' | 'error' | 'info';
  title: string;
  message?: string;
}
