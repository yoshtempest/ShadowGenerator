import { describe, expect, it } from 'vitest';
import { imageMetaItems } from './metadata';
import type { ImageOut } from '../types';

function imageWith(overrides: Partial<ImageOut> = {}): ImageOut {
  return {
    id: 'img-1',
    generation_id: 'gen-1',
    position: 0,
    seed: 42,
    width: 768,
    height: 1152,
    base_width: 512,
    base_height: 768,
    file_size: 1024,
    created_at: '2026-03-10T15:30:00Z',
    prompt: 'medieval warrior, epic fantasy concept art',
    original_prompt: 'medieval warrior',
    negative_prompt: 'low quality, cartoon',
    original_negative_prompt: 'low quality',
    model: 'DreamShaper_8_pruned.safetensors',
    mode: 'txt2img',
    steps: 25,
    cfg: 7,
    sampler: 'dpmpp_2m',
    scheduler: 'karras',
    style: 'fantasy',
    clip_skip: 1,
    vae: 'vae-ft-mse-840000-ema-pruned.safetensors',
    hires_fix: true,
    hires_scale: 1.5,
    hires_denoise: 0.45,
    hires_steps: 15,
    upscale_factor: 0,
    upscaler: null,
    loras: [],
    url: '/api/images/img-1/file',
    thumbnail_url: '/api/images/img-1/thumbnail',
    download_url: '/api/images/img-1/download',
    ...overrides,
  };
}

describe('imageMetaItems', () => {
  it('exibe modelo, resolução final, VAE, estilo, hires e amostragem', () => {
    const items = imageMetaItems(imageWith());
    const byLabel = Object.fromEntries(items.map((item) => [item.label, item.value]));
    expect(byLabel.Modelo).toBe('DreamShaper_8_pruned');
    expect(byLabel.Resolução).toBe('768 × 1152');
    expect(byLabel.Seed).toBe('#42');
    expect(byLabel.Passos).toBe('25 + 15 (Hires)');
    expect(byLabel.CFG).toBe('7');
    expect(byLabel.Amostrador).toBe('DPM++ 2M · Karras');
    expect(byLabel.Estilo).toBe('Fantasia épica');
    expect(byLabel.VAE).toBe('vae-ft-mse-840000-ema-pruned');
    expect(byLabel['Clip skip']).toBe('1');
    expect(byLabel['Hires fix']).toContain('1,5×');
    expect(byLabel['Hires fix']).toContain('0,45');
    expect(byLabel.Upscale).toBeUndefined();
    expect(byLabel.LoRAs).toBeUndefined();
  });

  it('inclui upscale e LoRAs quando presentes', () => {
    const items = imageMetaItems(
      imageWith({
        upscale_factor: 2,
        upscaler: 'RealESRGAN_x4plus.pth',
        loras: [{ name: 'detail.safetensors', strength_model: 0.7, strength_clip: 0.5 }],
        hires_fix: false,
        width: 1024,
        height: 1536,
      }),
    );
    const byLabel = Object.fromEntries(items.map((item) => [item.label, item.value]));
    expect(byLabel.Upscale).toBe('2× · RealESRGAN_x4plus');
    expect(byLabel.LoRAs).toBe('detail (0,7 / 0,5)');
    expect(byLabel.Passos).toBe('25');
    const res = items.find((item) => item.label === 'Resolução');
    expect(res?.title).toContain('Base 512 × 768');
  });
});
