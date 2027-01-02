/** Tipos espelhando os schemas públicos da API do ShadowGenerator. */

export type GenerationStatus = 'queued' | 'running' | 'completed' | 'failed' | 'cancelled';

export type GenerationStage =
  | 'queued'
  | 'researching'
  | 'preparing'
  | 'base'
  | 'hires'
  | 'vae'
  | 'upscale'
  | 'saving'
  | 'completed'
  | 'failed'
  | 'cancelled';

export interface ResearchSource {
  title: string;
  url: string;
  snippet: string;
}

export interface WebResearchInfo {
  original_prompt?: string;
  enriched_prompt?: string;
  summary?: string;
  query?: string;
  sources?: ResearchSource[];
  used_llm?: boolean;
  used_extract?: boolean;
  cached?: boolean;
  error?: string;
}

export interface PromptResearchOut {
  original_prompt: string;
  enriched_prompt: string;
  summary: string;
  query: string;
  sources: ResearchSource[];
  used_llm: boolean;
  used_extract: boolean;
  cached: boolean;
}

export interface TempestStatus {
  configured: boolean;
  url: string;
}

export interface GenerationMetrics {
  estimated_seconds?: number;
  total_duration_s?: number;
  stage_durations_s?: Record<string, number>;
  tiled_vae?: boolean;
  min_ram_available_mb?: number | null;
  max_swap_used_mb?: number | null;
  swap_active?: boolean;
  memory_profile?: string;
  reason?: string;
}

export interface LoraOut {
  name: string;
  strength_model: number;
  strength_clip: number;
}

export interface ImageOut {
  id: string;
  generation_id: string;
  position: number;
  seed: number;
  width: number;
  height: number;
  base_width: number;
  base_height: number;
  file_size: number;
  created_at: string;
  prompt: string;
  original_prompt: string;
  negative_prompt: string;
  original_negative_prompt: string;
  model: string;
  mode: string;
  steps: number;
  cfg: number;
  sampler: string;
  scheduler: string;
  style: string;
  clip_skip: number;
  vae: string;
  hires_fix: boolean;
  hires_scale: number;
  hires_denoise: number;
  hires_steps: number;
  hires_mode?: string;
  detail_enhance?: string;
  sharpen?: boolean;
  web_search?: boolean;
  web_research?: WebResearchInfo | null;
  denoise?: number;
  source_image_id?: string | null;
  source_image_url?: string | null;
  upscale_factor: number;
  upscaler: string | null;
  loras: LoraOut[];
  metrics?: GenerationMetrics | null;
  url: string;
  thumbnail_url: string;
  download_url: string;
}

export interface GenerationOut {
  id: string;
  status: GenerationStatus;
  stage?: GenerationStage | string;
  stage_label?: string;
  mode: string;
  prompt: string;
  original_prompt: string;
  negative_prompt: string;
  original_negative_prompt: string;
  model: string;
  width: number;
  height: number;
  output_width: number;
  output_height: number;
  count: number;
  seed: number;
  steps: number;
  cfg: number;
  sampler: string;
  scheduler: string;
  style: string;
  clip_skip: number;
  vae: string;
  hires_fix: boolean;
  hires_scale: number;
  hires_denoise: number;
  hires_steps: number;
  hires_mode?: string;
  detail_enhance?: string;
  sharpen?: boolean;
  web_search?: boolean;
  web_research?: WebResearchInfo | null;
  denoise?: number;
  source_image_id?: string | null;
  source_image_url?: string | null;
  upscale_factor: number;
  upscaler: string | null;
  loras: LoraOut[];
  progress: number;
  current_step: number;
  total_steps: number;
  current_image: number;
  queue_position: number | null;
  error: string | null;
  metrics?: GenerationMetrics | null;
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
  description?: string | null;
  license?: string | null;
  recommended?: boolean;
  is_fast_model?: boolean;
}

export interface AssetInfo {
  name: string;
  display_name: string;
  size_bytes: number;
  recommended: boolean;
  description: string | null;
  license: string | null;
}

export interface StylePresetInfo {
  id: string;
  label: string;
  description: string;
  suffix: string;
  negative_extra: string;
}

export interface ModelListOut {
  models: ModelInfo[];
  default_model: string | null;
  models_dir: string;
  supported_families: string[];
  vaes: AssetInfo[];
  upscalers: AssetInfo[];
  loras: AssetInfo[];
  embeddings?: AssetInfo[];
  default_vae: string | null;
  default_upscaler: string | null;
  styles: StylePresetInfo[];
}

export interface EngineStatus {
  online: boolean;
  busy?: boolean;
  consecutive_failures?: number;
  url: string;
  version: string | null;
  device_name: string | null;
  vram_total_mb: number | null;
  vram_free_mb: number | null;
  error: string | null;
  checked_at: string;
}

export interface ProfileLimits {
  profile: string;
  max_steps: number;
  max_hires_steps: number;
  max_total_steps: number;
  max_cfg: number;
  warn_cfg: number;
  warn_total_steps: number;
  max_diffusion_dimension: number;
  max_diffusion_pixels: number;
  max_output_dimension: number;
  max_output_pixels: number;
  max_hires_scale_large_base: number;
  allow_hires_above_1_5_with_upscale: boolean;
  max_count_hires: number;
  max_count_upscale: number;
}

export interface SystemResources {
  profile: string;
  ram_total_mb: number | null;
  ram_available_mb: number | null;
  swap_total_mb: number | null;
  swap_used_mb: number | null;
  limits: ProfileLimits;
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
  system?: SystemResources | null;
  tempest?: TempestStatus | null;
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
  mode: 'txt2img' | 'img2img';
  sampler?: string;
  scheduler?: string;
  clip_skip?: number;
  style?: string;
  vae?: string;
  hires_fix?: boolean;
  hires_scale?: number;
  hires_denoise?: number;
  hires_steps?: number;
  hires_mode?: 'auto' | 'pixel' | 'latent';
  detail_enhance?: 'off' | 'subtle' | 'strong';
  sharpen?: boolean;
  web_search?: boolean;
  source_image_id?: string;
  denoise?: number;
  upscale_factor?: number;
  upscaler?: string;
  loras?: LoraOut[];
}

export interface UpscaleImageRequest {
  upscale_factor?: 2 | 4;
  upscaler?: string;
  refine?: boolean;
  denoise?: number;
  steps?: number;
  sharpen?: boolean;
}


export interface ChatGenerationOptions {
  negative_prompt?: string;
  model?: string;
  width?: number;
  height?: number;
  count?: number;
  seed?: number;
  steps?: number;
  cfg?: number;
  mode?: 'txt2img' | 'img2img';
  sampler?: string;
  scheduler?: string;
  clip_skip?: number;
  style?: string;
  vae?: string;
  hires_fix?: boolean;
  hires_scale?: number;
  hires_denoise?: number;
  hires_steps?: number;
  hires_mode?: 'auto' | 'pixel' | 'latent';
  detail_enhance?: 'off' | 'subtle' | 'strong';
  sharpen?: boolean;
  web_search?: boolean;
  source_image_id?: string;
  denoise?: number;
  upscale_factor?: number;
  upscaler?: string;
  loras?: LoraOut[];
}

export type ChatRole = 'user' | 'assistant';

export interface ChatMessageOut {
  id: string;
  conversation_id: string;
  role: ChatRole;
  content: string;
  position: number;
  generation_id: string | null;
  generation: GenerationOut | null;
  meta: Record<string, unknown>;
  created_at: string;
}

export interface ChatConversationSummaryOut {
  id: string;
  title: string;
  preview: string;
  message_count: number;
  current_prompt: string;
  created_at: string;
  updated_at: string;
}

export interface ChatConversationOut extends ChatConversationSummaryOut {
  state: Record<string, unknown>;
  messages: ChatMessageOut[];
}

export interface ChatConversationListOut {
  items: ChatConversationSummaryOut[];
  total: number;
  limit: number;
  offset: number;
}

export interface ChatTurnOut {
  conversation: ChatConversationOut;
  user_message: ChatMessageOut;
  assistant_message: ChatMessageOut;
  generation: GenerationOut | null;
}

export interface ProgressEventData {
  id: string;
  status: GenerationStatus;
  stage?: GenerationStage | string;
  stage_label?: string;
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
  | { type: 'generation.stage'; data: ProgressEventData }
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
