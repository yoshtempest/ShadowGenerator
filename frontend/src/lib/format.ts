import type { GenerationStatus } from '../types';
import { FAMILY_LABELS, STYLE_OPTIONS } from './constants';

const dateTimeFormatter = new Intl.DateTimeFormat('pt-BR', {
  dateStyle: 'short',
  timeStyle: 'short',
});

const integerFormatter = new Intl.NumberFormat('pt-BR');

export function formatNumber(value: number): string {
  return integerFormatter.format(value);
}

/** 1536 bytes -> "1,5 KB"; 4265146304 -> "3,97 GB". */
export function formatBytes(bytes: number): string {
  if (!Number.isFinite(bytes) || bytes < 0) return '—';
  if (bytes < 1024) return `${Math.round(bytes)} B`;
  const units = ['KB', 'MB', 'GB', 'TB'];
  let value = bytes;
  let unit = -1;
  do {
    value /= 1024;
    unit += 1;
  } while (value >= 1024 && unit < units.length - 1);
  const digits = value >= 100 ? 0 : value >= 10 ? 1 : 2;
  return `${value.toLocaleString('pt-BR', {
    maximumFractionDigits: digits,
  })} ${units[unit]}`;
}

export function formatVram(mb: number | null | undefined): string {
  if (mb == null || !Number.isFinite(mb)) return '—';
  const gb = mb / 1024;
  return `${gb.toLocaleString('pt-BR', { maximumFractionDigits: 1 })} GB`;
}

/** Segundos -> "45 s", "1 min 05 s" ou "1 h 02 min". */
export function formatDuration(totalSeconds: number): string {
  if (!Number.isFinite(totalSeconds)) return '—';
  const seconds = Math.max(0, Math.round(totalSeconds));
  if (seconds < 60) return `${seconds} s`;
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) {
    const rest = seconds % 60;
    return rest > 0 ? `${minutes} min ${String(rest).padStart(2, '0')} s` : `${minutes} min`;
  }
  const hours = Math.floor(minutes / 60);
  const restMinutes = minutes % 60;
  return restMinutes > 0 ? `${hours} h ${String(restMinutes).padStart(2, '0')} min` : `${hours} h`;
}

/** Cronômetro: 0 -> "00:00", 83 -> "01:23", 3723 -> "01:02:03". */
export function formatClock(totalSeconds: number): string {
  const safe = Math.max(0, Math.floor(Number.isFinite(totalSeconds) ? totalSeconds : 0));
  const hours = Math.floor(safe / 3600);
  const minutes = Math.floor((safe % 3600) / 60);
  const seconds = safe % 60;
  const base = `${String(minutes).padStart(2, '0')}:${String(seconds).padStart(2, '0')}`;
  return hours > 0 ? `${String(hours).padStart(2, '0')}:${base}` : base;
}

export function durationBetween(startIso: string | null, endIso: string | null): number | null {
  if (!startIso || !endIso) return null;
  const start = new Date(startIso).getTime();
  const end = new Date(endIso).getTime();
  if (!Number.isFinite(start) || !Number.isFinite(end) || end < start) return null;
  return (end - start) / 1000;
}

export function formatDateTime(iso: string): string {
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return '—';
  return dateTimeFormatter.format(date);
}

/** "agora mesmo", "há 12 min", "há 3 h" ou a data completa. */
export function formatRelativeTime(iso: string, now: number = Date.now()): string {
  const date = new Date(iso);
  const time = date.getTime();
  if (Number.isNaN(time)) return '—';
  const diffSeconds = Math.max(0, Math.floor((now - time) / 1000));
  if (diffSeconds < 45) return 'agora mesmo';
  const diffMinutes = Math.floor(diffSeconds / 60);
  if (diffMinutes < 60) return `há ${Math.max(1, diffMinutes)} min`;
  const diffHours = Math.floor(diffMinutes / 60);
  if (diffHours < 24) return `há ${diffHours} h`;
  return formatDateTime(iso);
}

export function formatPercent(value: number): string {
  if (!Number.isFinite(value)) return '0%';
  const clamped = Math.min(100, Math.max(0, value));
  return `${clamped.toLocaleString('pt-BR', { maximumFractionDigits: 1 })}%`;
}

/** "cuda:0 NVIDIA GeForce GTX 1660 SUPER : cudaMallocAsync" -> "NVIDIA GeForce GTX 1660 SUPER". */
export function shortDeviceName(name: string | null | undefined): string | null {
  if (!name) return null;
  const cleaned = name
    .replace(/^cuda:\d+\s*/i, '')
    .replace(/\s*:\s*cudaMallocAsync\s*$/i, '')
    .trim();
  return cleaned || null;
}

export function familyLabel(family: string): string {
  return FAMILY_LABELS[family] ?? family.toUpperCase();
}

/** Nomes amigáveis para checkpoints conhecidos; senão usa o nome gerado pela API. */
export function friendlyModelName(model: { name: string; display_name: string }): string {
  if (/v1[-_ ]?5[-_ ]?pruned/i.test(model.name)) return 'Stable Diffusion 1.5';
  return model.display_name || model.name;
}

export function isActiveStatus(status: GenerationStatus): boolean {
  return status === 'queued' || status === 'running';
}

export function isTerminalStatus(status: GenerationStatus): boolean {
  return status === 'completed' || status === 'failed' || status === 'cancelled';
}

export function truncate(text: string, maxLength: number): string {
  const normalized = text.replace(/\s+/g, ' ').trim();
  if (normalized.length <= maxLength) return normalized;
  if (maxLength <= 1) return '…';
  return `${normalized.slice(0, maxLength - 1).trimEnd()}…`;
}

/** Nome curto para exibição em metadados (sem extensão nem caminho). */
export function shortModelName(name: string): string {
  if (/v1[-_ ]?5[-_ ]?pruned/i.test(name)) return 'Stable Diffusion 1.5';
  const base = name.includes('/') ? (name.split('/').pop() ?? name) : name;
  const withoutExtension = base.replace(/\.(safetensors|ckpt|pt|pth)$/i, '');
  return withoutExtension || name;
}

/** 7 -> "7"; 7.5 -> "7,5". */
export function formatCfgValue(value: number): string {
  return value.toLocaleString('pt-BR', { maximumFractionDigits: 2 });
}

const SAMPLER_LABELS: Record<string, string> = {
  dpmpp_2m: 'DPM++ 2M',
  dpmpp_2m_sde: 'DPM++ 2M SDE',
  dpmpp_3m_sde: 'DPM++ 3M SDE',
  euler: 'Euler',
  euler_ancestral: 'Euler ancestral',
  heun: 'Heun',
};

const SCHEDULER_LABELS: Record<string, string> = {
  karras: 'Karras',
  normal: 'Normal',
  exponential: 'Exponential',
  sgm_uniform: 'SGM Uniform',
  simple: 'Simple',
};

export function samplerLabel(sampler: string, scheduler: string): string {
  const prettySampler = SAMPLER_LABELS[sampler] ?? sampler;
  const prettyScheduler = SCHEDULER_LABELS[scheduler] ?? scheduler;
  return `${prettySampler} · ${prettyScheduler}`;
}

export function styleLabel(style: string): string {
  return STYLE_OPTIONS.find((item) => item.id === style)?.label ?? style;
}

export function vaeLabel(vae: string): string {
  if (!vae || vae === 'embedded') return 'Embutido no checkpoint';
  if (vae === 'auto') return 'Automático';
  return shortModelName(vae);
}
