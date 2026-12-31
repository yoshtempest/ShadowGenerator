import { describe, expect, it } from 'vitest';
import {
  durationBetween,
  familyLabel,
  formatBytes,
  formatCfgValue,
  formatClock,
  formatDateTime,
  formatDuration,
  formatPercent,
  formatRelativeTime,
  formatVram,
  friendlyModelName,
  isActiveStatus,
  isTerminalStatus,
  samplerLabel,
  shortDeviceName,
  shortModelName,
  styleLabel,
  truncate,
  vaeLabel,
} from './format';

describe('formatBytes', () => {
  it('formata bytes, KB, MB e GB com vírgula decimal', () => {
    expect(formatBytes(512)).toBe('512 B');
    expect(formatBytes(1536)).toBe('1,5 KB');
    expect(formatBytes(1024 * 1024)).toBe('1 MB');
    expect(formatBytes(4265146304)).toBe('3,97 GB');
  });

  it('arredonda valores grandes sem casas decimais', () => {
    expect(formatBytes(150 * 1024)).toBe('150 KB');
    expect(formatBytes(20 * 1024 * 1024)).toBe('20 MB');
  });

  it('retorna travessão para valores inválidos', () => {
    expect(formatBytes(-1)).toBe('—');
    expect(formatBytes(Number.NaN)).toBe('—');
  });
});

describe('formatVram', () => {
  it('converte MiB para GB', () => {
    expect(formatVram(6144)).toBe('6 GB');
    expect(formatVram(5120)).toBe('5 GB');
    expect(formatVram(6000)).toBe('5,9 GB');
  });

  it('retorna travessão quando ausente', () => {
    expect(formatVram(null)).toBe('—');
    expect(formatVram(undefined)).toBe('—');
  });
});

describe('formatDuration', () => {
  it('formata segundos, minutos e horas', () => {
    expect(formatDuration(0)).toBe('0 s');
    expect(formatDuration(45.4)).toBe('45 s');
    expect(formatDuration(60)).toBe('1 min');
    expect(formatDuration(65)).toBe('1 min 05 s');
    expect(formatDuration(3600)).toBe('1 h');
    expect(formatDuration(3720)).toBe('1 h 02 min');
  });

  it('trata valores inválidos', () => {
    expect(formatDuration(Number.NaN)).toBe('—');
    expect(formatDuration(-10)).toBe('0 s');
  });
});

describe('formatClock', () => {
  it('formata cronômetro com dois dígitos', () => {
    expect(formatClock(0)).toBe('00:00');
    expect(formatClock(83)).toBe('01:23');
    expect(formatClock(3723)).toBe('01:02:03');
  });

  it('protege contra valores inválidos', () => {
    expect(formatClock(-5)).toBe('00:00');
    expect(formatClock(Number.POSITIVE_INFINITY)).toBe('00:00');
  });
});

describe('durationBetween', () => {
  it('calcula a diferença em segundos', () => {
    expect(durationBetween('2026-01-01T10:00:00Z', '2026-01-01T10:01:30Z')).toBe(90);
  });

  it('retorna null para intervalos incompletos ou invertidos', () => {
    expect(durationBetween(null, '2026-01-01T10:00:00Z')).toBeNull();
    expect(durationBetween('2026-01-01T10:00:00Z', null)).toBeNull();
    expect(durationBetween('2026-01-01T10:01:00Z', '2026-01-01T10:00:00Z')).toBeNull();
  });
});

describe('formatDateTime e formatRelativeTime', () => {
  const iso = '2026-03-10T15:30:00Z';

  it('produz uma data legível em pt-BR', () => {
    const formatted = formatDateTime(iso);
    expect(formatted).toMatch(/\d{2}\/\d{2}\/\d{4}/);
    expect(formatDateTime('inválida')).toBe('—');
  });

  it('descreve o tempo relativo', () => {
    const now = new Date(iso).getTime();
    expect(formatRelativeTime(iso, now + 10_000)).toBe('agora mesmo');
    expect(formatRelativeTime(iso, now + 120_000)).toBe('há 2 min');
    expect(formatRelativeTime(iso, now + 2 * 3600_000)).toBe('há 2 h');
    expect(formatRelativeTime(iso, now + 3 * 24 * 3600_000)).toBe(formatDateTime(iso));
    expect(formatRelativeTime('inválida')).toBe('—');
  });
});

describe('formatPercent', () => {
  it('limita entre 0 e 100 e usa vírgula decimal', () => {
    expect(formatPercent(42.55)).toBe('42,6%');
    expect(formatPercent(150)).toBe('100%');
    expect(formatPercent(-3)).toBe('0%');
    expect(formatPercent(Number.NaN)).toBe('0%');
  });
});

describe('nomes e rótulos', () => {
  it('encurta o nome do dispositivo CUDA', () => {
    expect(shortDeviceName('cuda:0 NVIDIA GeForce GTX 1660 SUPER : cudaMallocAsync')).toBe(
      'NVIDIA GeForce GTX 1660 SUPER',
    );
    expect(shortDeviceName(null)).toBeNull();
    expect(shortDeviceName('')).toBeNull();
  });

  it('traduz famílias de modelos', () => {
    expect(familyLabel('sd15')).toBe('Stable Diffusion 1.5');
    expect(familyLabel('sdxl')).toBe('SDXL');
    expect(familyLabel('outra')).toBe('OUTRA');
  });

  it('dá nomes amigáveis aos checkpoints conhecidos', () => {
    expect(
      friendlyModelName({
        name: 'v1-5-pruned-emaonly.safetensors',
        display_name: 'v1 5 pruned emaonly',
      }),
    ).toBe('Stable Diffusion 1.5');
    expect(
      friendlyModelName({ name: 'dreamshaper_8.safetensors', display_name: 'dreamshaper 8' }),
    ).toBe('dreamshaper 8');
    expect(shortModelName('sub/v1-5-pruned-emaonly.safetensors')).toBe('Stable Diffusion 1.5');
    expect(shortModelName('pastas/dreamshaper_8.safetensors')).toBe('dreamshaper_8');
    expect(shortModelName('meu-modelo.ckpt')).toBe('meu-modelo');
  });

  it('formata amostrador, CFG e estados', () => {
    expect(samplerLabel('dpmpp_2m', 'karras')).toBe('DPM++ 2M · Karras');
    expect(samplerLabel('euler', 'normal')).toBe('Euler · Normal');
    expect(formatCfgValue(7)).toBe('7');
    expect(formatCfgValue(7.5)).toBe('7,5');
    expect(styleLabel('fantasy')).toBe('Fantasia épica');
    expect(styleLabel('custom')).toBe('custom');
    expect(vaeLabel('')).toBe('Embutido no checkpoint');
    expect(vaeLabel('embedded')).toBe('Embutido no checkpoint');
    expect(vaeLabel('auto')).toBe('Automático');
    expect(vaeLabel('vae-ft-mse.safetensors')).toBe('vae-ft-mse');
    expect(isActiveStatus('queued')).toBe(true);
    expect(isActiveStatus('running')).toBe(true);
    expect(isActiveStatus('completed')).toBe(false);
    expect(isTerminalStatus('completed')).toBe(true);
    expect(isTerminalStatus('failed')).toBe(true);
    expect(isTerminalStatus('cancelled')).toBe(true);
    expect(isTerminalStatus('queued')).toBe(false);
  });
});

describe('truncate', () => {
  it('normaliza espaços e corta com reticências', () => {
    expect(truncate('  um   texto\ncom quebras  ', 100)).toBe('um texto com quebras');
    expect(truncate('abcdefghij', 5)).toBe('abcd…');
    expect(truncate('abc', 1)).toBe('…');
  });
});
