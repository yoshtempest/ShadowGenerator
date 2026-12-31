import type { ImageOut } from '../types';
import {
  formatBytes,
  formatCfgValue,
  formatDateTime,
  formatDuration,
  samplerLabel,
  shortModelName,
  styleLabel,
  vaeLabel,
} from './format';

export interface MetaItem {
  label: string;
  value: string;
  title?: string;
}

function formatScale(value: number): string {
  return value.toLocaleString('pt-BR', { maximumFractionDigits: 2 });
}

function formatDenoise(value: number): string {
  return value.toLocaleString('pt-BR', {
    minimumFractionDigits: 2,
    maximumFractionDigits: 2,
  });
}

const STAGE_SHORT_NAMES: Record<string, string> = {
  preparing: 'prep',
  base: 'base',
  hires: 'hires',
  vae: 'VAE',
  upscale: 'upscale',
  saving: 'salvar',
};

const DETAIL_LABELS: Record<string, string> = {
  off: 'Desligado',
  subtle: 'Suave (FreeU + RescaleCFG)',
  strong: 'Forte (FreeU + PAG + RescaleCFG)',
};

const HIRES_MODE_LABELS: Record<string, string> = {
  pixel: 'pixel-space',
  latent: 'latente',
  auto: 'auto',
};

/** Metadados completos exibidos no Viewer e no Lightbox. */
export function imageMetaItems(image: ImageOut): MetaItem[] {
  const baseWidth = image.base_width ?? image.width;
  const baseHeight = image.base_height ?? image.height;
  const hiresModeText = image.hires_mode ? HIRES_MODE_LABELS[image.hires_mode] : null;
  const items: MetaItem[] = [
    { label: 'Modelo', value: shortModelName(image.model), title: image.model },
    {
      label: 'Resolução',
      value: `${image.width} × ${image.height}`,
      title:
        baseWidth !== image.width || baseHeight !== image.height
          ? `Base ${baseWidth} × ${baseHeight} → final ${image.width} × ${image.height}`
          : `${image.width} × ${image.height}`,
    },
    { label: 'Seed', value: `#${image.seed}` },
    {
      label: 'Passos',
      value: image.hires_fix
        ? `${image.steps} + ${image.hires_steps} (Hires)`
        : String(image.steps),
    },
    { label: 'CFG', value: formatCfgValue(image.cfg) },
    { label: 'Amostrador', value: samplerLabel(image.sampler, image.scheduler) },
    { label: 'Estilo', value: styleLabel(image.style) },
    {
      label: 'VAE',
      value: image.metrics?.tiled_vae ? `${vaeLabel(image.vae)} (tiled)` : vaeLabel(image.vae),
      title: image.vae,
    },
    { label: 'Clip skip', value: String(image.clip_skip ?? 1) },
    {
      label: 'Hires fix',
      value: image.hires_fix
        ? `${formatScale(image.hires_scale)}×${hiresModeText ? ` (${hiresModeText})` : ''} · denoise ${formatDenoise(image.hires_denoise)} · ${image.hires_steps} passos`
        : 'Desligado',
    },
  ];
  if (image.detail_enhance && image.detail_enhance !== 'off') {
    items.push({
      label: 'Realce',
      value: DETAIL_LABELS[image.detail_enhance] ?? image.detail_enhance,
    });
  }
  if (image.sharpen) {
    items.push({ label: 'Nitidez final', value: 'Unsharp sutil' });
  }
  if (image.web_research?.summary) {
    const count = image.web_research.sources?.length ?? 0;
    items.push({
      label: 'Busca Tempest-AI',
      value: count > 0 ? `${count} ${count === 1 ? 'fonte' : 'fontes'}` : 'Ativa',
      title: image.web_research.summary,
    });
  }
  if (image.mode === 'img2img' && image.denoise != null) {
    items.push({ label: 'Modo', value: `img2img (denoise ${formatDenoise(image.denoise)})` });
  } else if (image.mode === 'upscale') {
    items.push({ label: 'Modo', value: 'Aprimorar HD (upscale)' });
  }
  if (image.upscale_factor > 0) {
    items.push({
      label: 'Upscale',
      value: `${image.upscale_factor}× · ${image.upscaler ? shortModelName(image.upscaler) : 'automático'}`,
      title: image.upscaler ?? undefined,
    });
  }
  if (image.loras && image.loras.length > 0) {
    items.push({
      label: 'LoRAs',
      value: image.loras
        .map(
          (lora) =>
            `${shortModelName(lora.name)} (${formatScale(lora.strength_model)} / ${formatScale(lora.strength_clip)})`,
        )
        .join(', '),
    });
  }
  if (image.metrics?.total_duration_s != null && Number.isFinite(image.metrics.total_duration_s)) {
    const stages = image.metrics.stage_durations_s ?? {};
    const breakdown = Object.entries(stages)
      .filter(([, secs]) => typeof secs === 'number' && secs >= 0.5)
      .map(([key, secs]) => `${STAGE_SHORT_NAMES[key] ?? key} ${formatDuration(secs)}`)
      .join(' · ');
    items.push({
      label: 'Tempo total',
      value: formatDuration(image.metrics.total_duration_s),
      title: breakdown || undefined,
    });
  }
  items.push(
    { label: 'Criada em', value: formatDateTime(image.created_at) },
    { label: 'Arquivo', value: formatBytes(image.file_size) },
  );
  return items;
}
