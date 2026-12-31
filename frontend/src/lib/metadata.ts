import type { ImageOut } from '../types';
import {
  formatBytes,
  formatCfgValue,
  formatDateTime,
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

/** Metadados completos exibidos no Viewer e no Lightbox. */
export function imageMetaItems(image: ImageOut): MetaItem[] {
  const baseWidth = image.base_width ?? image.width;
  const baseHeight = image.base_height ?? image.height;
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
    { label: 'VAE', value: vaeLabel(image.vae), title: image.vae },
    { label: 'Clip skip', value: String(image.clip_skip ?? 1) },
    {
      label: 'Hires fix',
      value: image.hires_fix
        ? `${formatScale(image.hires_scale)}× · denoise ${formatDenoise(image.hires_denoise)} · ${image.hires_steps} passos`
        : 'Desligado',
    },
  ];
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
  items.push(
    { label: 'Criada em', value: formatDateTime(image.created_at) },
    { label: 'Arquivo', value: formatBytes(image.file_size) },
  );
  return items;
}
