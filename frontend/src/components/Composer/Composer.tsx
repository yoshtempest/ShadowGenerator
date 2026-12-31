import {
  useCallback,
  useMemo,
  useRef,
  useState,
  type CSSProperties,
  type FormEvent,
  type KeyboardEvent,
} from 'react';
import { errorMessage, researchPrompt } from '../../lib/api';
import {
  CUSTOM_RESOLUTION_ID,
  DEFAULT_NEGATIVE_PROMPT,
  DEFAULT_PROFILE_LIMITS,
  DETAIL_ENHANCE_OPTIONS,
  EMBEDDED_VAE,
  HIRES_MODE_OPTIONS,
  LIMITS,
  PROMPT_EXAMPLES,
  QUALITY_PRESETS,
  RESOLUTION_PRESETS,
  SAMPLER_OPTIONS,
  SCHEDULER_OPTIONS,
  STYLE_OPTIONS,
  type QualityPresetId,
} from '../../lib/constants';
import {
  buildGenerationRequest,
  composeBuilderPrompt,
  detectQualityPreset,
  estimateClipTokens,
  estimateGenerationCost,
  planForForm,
  qualityPresetPatch,
  resolveDimensions,
  type ComposerForm,
  type DetailEnhanceMode,
  type HiresMode,
} from '../../lib/form';
import {
  familyLabel,
  formatBytes,
  formatDuration,
  formatNumber,
  friendlyModelName,
  samplerLabel,
} from '../../lib/format';
import { getFormWarnings, validateForm } from '../../lib/validation';
import type {
  AssetInfo,
  GenerationOut,
  GenerationRequest,
  ModelInfo,
  ProfileLimits,
  PromptResearchOut,
  TempestStatus,
} from '../../types';
import {
  CheckIcon,
  ChevronDownIcon,
  DiceIcon,
  InfoIcon,
  PlusIcon,
  MinusIcon,
  RefreshCwIcon,
  SlidersIcon,
  SparklesIcon,
  TrashIcon,
} from '../Icons';
import styles from './Composer.module.css';

interface ComposerProps {
  form: ComposerForm;
  onChange: (patch: Partial<ComposerForm>) => void;
  models: ModelInfo[];
  defaultModel: string | null;
  modelsLoaded: boolean;
  modelsError: string | null;
  modelsDir: string;
  vaes: AssetInfo[];
  upscalers: AssetInfo[];
  loras: AssetInfo[];
  embeddings?: AssetInfo[];
  defaultVae: string | null;
  defaultUpscaler: string | null;
  engineOnline: boolean;
  serverOnline: boolean;
  activeJob: GenerationOut | null;
  submitting: boolean;
  limits?: ProfileLimits;
  tempest?: TempestStatus | null;
  onGenerate: (payload: GenerationRequest, estimatedSeconds?: number) => Promise<GenerationOut | null>;
  onRefreshModels: () => Promise<boolean>;
}

interface PromptBuilderState {
  subject: string;
  details: string;
  setting: string;
  lighting: string;
  camera: string;
  finish: string;
}

const BUILDER_LIGHTING: ReadonlyArray<[string, string]> = [
  ['', 'Automática'],
  ['dramatic cinematic lighting, volumetric fog', 'Dramática e cinematográfica'],
  ['soft natural light, golden hour', 'Luz natural suave / hora dourada'],
  ['neon lights reflecting on wet asphalt, moody atmosphere', 'Neon sob chuva'],
  ['bioluminescent glow, god rays, soft mist', 'Bioluminescente / raios de luz'],
];

const BUILDER_CAMERA: ReadonlyArray<[string, string]> = [
  ['', 'Automática'],
  ['85mm lens, shallow depth of field, sharp focus', 'Retrato 85mm (fundo desfocado)'],
  ['wide-angle street photography, 35mm film', 'Grande angular 35mm'],
  ['macro details, crisp focus', 'Macro e detalhes'],
  ['aerial view, epic composition', 'Vista aérea épica'],
];

const BUILDER_FINISH: ReadonlyArray<[string, string]> = [
  ['', 'Sem acabamento extra'],
  ['highly detailed, sharp focus', 'Detalhes e foco nítido'],
  ['highly detailed, sharp focus, digital painting', 'Pintura digital detalhada'],
  ['photorealistic, natural skin texture, sharp focus', 'Fotorrealista com pele natural'],
];

const EMPTY_BUILDER: PromptBuilderState = {
  subject: '',
  details: '',
  setting: '',
  lighting: '',
  camera: '',
  finish: '',
};

function formatCfg(value: number): string {
  return value.toLocaleString('pt-BR', { maximumFractionDigits: 2 });
}

function formatScale(value: number): string {
  return `${value.toLocaleString('pt-BR', { maximumFractionDigits: 2 })}×`;
}

function aspectShape(width: number, height: number): { width: number; height: number } {
  const max = Math.max(width, height, 1);
  const scale = 25 / max;
  return {
    width: Math.max(5, Math.round(width * scale)),
    height: Math.max(5, Math.round(height * scale)),
  };
}

function pickSeed(): number {
  if (typeof crypto !== 'undefined' && typeof crypto.getRandomValues === 'function') {
    const buffer = new Uint32Array(1);
    crypto.getRandomValues(buffer);
    return buffer[0] ?? 0;
  }
  return Math.floor(Math.random() * (LIMITS.maxSeed + 1));
}

function clampLoraStrength(value: number): number {
  if (!Number.isFinite(value)) return 0;
  return Math.round(Math.min(LIMITS.maxLoraStrength, Math.max(0, value)) * 100) / 100;
}

export function Composer({
  form,
  onChange,
  models,
  defaultModel: _defaultModel,
  modelsLoaded,
  modelsError,
  modelsDir,
  vaes,
  upscalers,
  loras,
  embeddings = [],
  defaultVae,
  defaultUpscaler,
  engineOnline,
  serverOnline,
  activeJob,
  submitting,
  limits = DEFAULT_PROFILE_LIMITS,
  tempest = null,
  onGenerate,
  onRefreshModels,
}: ComposerProps) {
  const [attempted, setAttempted] = useState(false);
  const [refreshingModels, setRefreshingModels] = useState(false);
  const [builderOpen, setBuilderOpen] = useState(false);
  const [builder, setBuilder] = useState<PromptBuilderState>(EMPTY_BUILDER);
  const [researching, setResearching] = useState(false);
  const [researchResult, setResearchResult] = useState<PromptResearchOut | null>(null);
  const [researchError, setResearchError] = useState<string | null>(null);
  const promptRef = useRef<HTMLTextAreaElement>(null);
  const customWidthRef = useRef<HTMLInputElement>(null);
  const seedRef = useRef<HTMLInputElement>(null);

  const supportedModels = useMemo(() => models.filter((model) => model.supported), [models]);
  const unsupportedModels = useMemo(() => models.filter((model) => !model.supported), [models]);
  const selectedModel = useMemo(
    () => supportedModels.find((model) => model.name === form.model) ?? supportedModels[0] ?? null,
    [supportedModels, form.model],
  );

  const selectedFamily = selectedModel?.family ?? 'sd15';
  const isSdxl = selectedFamily === 'sdxl';
  const errors = useMemo(
    () => validateForm(form, limits, selectedFamily),
    [form, limits, selectedFamily],
  );
  const warnings = useMemo(() => getFormWarnings(form, limits), [form, limits]);
  const isCustom = form.resolutionId === CUSTOM_RESOLUTION_ID;
  const { width, height } = resolveDimensions(form);
  const plan = useMemo(() => planForForm(form, limits), [form, limits]);
  const estimate = useMemo(() => estimateGenerationCost(form, limits), [form, limits]);
  const pixelProduct = width * height;
  const hasSizeError = Boolean(errors.size);
  const showPromptError = Boolean(errors.prompt) && attempted;
  const showSeedError = Boolean(errors.seed);
  const showNegativeError = Boolean(errors.negativePrompt);
  const promptLength = form.prompt.length;
  const negativeLength = form.negativePrompt.length;
  const estimatedTokens = estimateClipTokens(form.prompt);
  const longPrompt = estimatedTokens > LIMITS.clipTokenHint;
  const selectedStyle =
    STYLE_OPTIONS.find((item) => item.id === form.style) ?? STYLE_OPTIONS[0]!;
  const qualityPreset = detectQualityPreset(form);
  const hasUpscaler = upscalers.length > 0;
  const selectedVae = vaes.find((item) => item.name === form.vae);
  const vaeKnown =
    form.vae === 'auto' || form.vae === EMBEDDED_VAE || selectedVae !== undefined;
  const upscalerKnown =
    form.upscaler === '' || upscalers.some((item) => item.name === form.upscaler);
  const availableLoras = loras.filter(
    (item) => !form.loras.some((selected) => selected.name === item.name),
  );
  const builderPreview = composeBuilderPrompt([
    builder.subject,
    builder.details,
    builder.setting,
    builder.lighting,
    builder.camera,
    builder.finish,
  ]);

  const submitBlocker: { disabled: boolean; hint: string; warning?: boolean } = useMemo(() => {
    if (!serverOnline) {
      return {
        disabled: true,
        hint: 'Sem conexão com o servidor local. Tentando reconectar…',
        warning: true,
      };
    }
    if (activeJob) {
      return {
        disabled: true,
        hint:
          activeJob.status === 'queued'
            ? 'Sua geração está na fila. Acompanhe o progresso no painel de resultado.'
            : 'Geração em andamento. Acompanhe o progresso no painel de resultado.',
      };
    }
    if (submitting) {
      return { disabled: true, hint: 'Enviando sua solicitação ao servidor local…' };
    }
    if (!modelsLoaded) {
      if (modelsError) {
        return { disabled: true, hint: 'Não foi possível carregar os modelos.', warning: true };
      }
      return { disabled: true, hint: 'Procurando modelos disponíveis…' };
    }
    if (supportedModels.length === 0) {
      return {
        disabled: true,
        hint:
          models.length === 0
            ? 'Instale um modelo Stable Diffusion 1.5 para começar.'
            : 'Nenhum modelo compatível com esta versão foi encontrado.',
        warning: true,
      };
    }
    if (!engineOnline) {
      return {
        disabled: true,
        hint: 'O motor está offline. Inicie o ComfyUI para gerar imagens.',
        warning: true,
      };
    }
    return { disabled: false, hint: 'Dica: pressione Ctrl/⌘ + Enter para gerar rapidamente.' };
  }, [
    serverOnline,
    activeJob,
    submitting,
    modelsLoaded,
    modelsError,
    supportedModels.length,
    models.length,
    engineOnline,
  ]);

  const handleRefreshModels = useCallback(async () => {
    setRefreshingModels(true);
    try {
      await onRefreshModels();
    } finally {
      setRefreshingModels(false);
    }
  }, [onRefreshModels]);

  const submit = useCallback(async () => {
    if (submitBlocker.disabled) return;
    const currentErrors = validateForm(form, limits, selectedFamily);
    if (Object.values(currentErrors).some(Boolean)) {
      setAttempted(true);
      window.requestAnimationFrame(() => {
        if (currentErrors.prompt) promptRef.current?.focus();
        else if (currentErrors.size) customWidthRef.current?.focus();
        else if (currentErrors.seed) seedRef.current?.focus();
      });
      return;
    }
    setAttempted(false);
    await onGenerate(buildGenerationRequest(form), estimate.estimatedSeconds);
  }, [estimate.estimatedSeconds, form, limits, onGenerate, selectedFamily, submitBlocker.disabled]);

  const handleSubmit = (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault();
    void submit();
  };

  const handlePromptKeyDown = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    if ((event.ctrlKey || event.metaKey) && event.key === 'Enter') {
      event.preventDefault();
      void submit();
    }
  };

  const handleQualityPreset = useCallback(
    (preset: Exclude<QualityPresetId, 'custom'>) => {
      onChange(qualityPresetPatch(preset, hasUpscaler));
    },
    [hasUpscaler, onChange],
  );

  const addLora = useCallback(
    (name: string) => {
      if (!name) return;
      if (form.loras.length >= LIMITS.maxLoras) return;
      if (form.loras.some((item) => item.name === name)) return;
      onChange({
        loras: [
          ...form.loras,
          {
            name,
            strengthModel: LIMITS.defaultLoraStrength,
            strengthClip: LIMITS.defaultLoraStrength,
          },
        ],
      });
    },
    [form.loras, onChange],
  );

  const updateLora = useCallback(
    (index: number, patch: Partial<{ strengthModel: number; strengthClip: number }>) => {
      onChange({
        loras: form.loras.map((item, itemIndex) =>
          itemIndex === index ? { ...item, ...patch } : item,
        ),
      });
    },
    [form.loras, onChange],
  );

  const removeLora = useCallback(
    (index: number) => {
      onChange({ loras: form.loras.filter((_, itemIndex) => itemIndex !== index) });
    },
    [form.loras, onChange],
  );

  const applyBuilder = useCallback(() => {
    if (!builderPreview) return;
    onChange({ prompt: builderPreview.slice(0, LIMITS.maxPromptLength) });
    promptRef.current?.focus();
  }, [builderPreview, onChange]);

  const handleResearch = useCallback(async () => {
    const trimmed = form.prompt.trim();
    if (!trimmed || researching) return;
    setResearching(true);
    setResearchError(null);
    try {
      const result = await researchPrompt({ prompt: trimmed, style: form.style });
      setResearchResult(result);
    } catch (error) {
      setResearchError(errorMessage(error));
    } finally {
      setResearching(false);
    }
  }, [form.prompt, form.style, researching]);

  const applyResearchPrompt = useCallback(() => {
    if (!researchResult?.enriched_prompt) return;
    onChange({
      prompt: researchResult.enriched_prompt.slice(0, LIMITS.maxPromptLength),
      webSearch: false,
    });
    promptRef.current?.focus();
  }, [onChange, researchResult]);

  const applySdxlPreset = useCallback(() => {
    const fast = Boolean(selectedModel?.is_fast_model);
    onChange({
      resolutionId: 'square-1024',
      steps: fast ? 6 : 20,
      cfg: fast ? 2 : 6,
      hiresFix: false,
      upscaleFactor: 0,
      count: 1,
      vae: 'auto',
    });
  }, [onChange, selectedModel?.is_fast_model]);

  const insertEmbedding = useCallback(
    (filename: string) => {
      const stem = filename.replace(/\.[^.]+$/, '');
      const token = `embedding:${stem}`;
      if (form.negativePrompt.toLowerCase().includes(token.toLowerCase())) return;
      const base = form.negativePrompt.trim().replace(/,\s*$/, '');
      const next = base ? `${token}, ${base}` : token;
      onChange({ negativePrompt: next.slice(0, LIMITS.maxNegativePromptLength) });
    },
    [form.negativePrompt, onChange],
  );

  const stepsFill = `${((Math.min(form.steps, limits.max_steps) - LIMITS.minSteps) / Math.max(1, limits.max_steps - LIMITS.minSteps)) * 100}%`;
  const cfgFill = `${((Math.min(form.cfg, limits.max_cfg) - LIMITS.minCfg) / Math.max(1, limits.max_cfg - LIMITS.minCfg)) * 100}%`;
  const hiresScaleFill = `${((form.hiresScale - LIMITS.minHiresScale) / (LIMITS.maxHiresScale - LIMITS.minHiresScale)) * 100}%`;
  const hiresDenoiseFill = `${((form.hiresDenoise - LIMITS.minHiresDenoise) / (LIMITS.maxHiresDenoise - LIMITS.minHiresDenoise)) * 100}%`;
  const seedSummary =
    form.seedMode === 'random' ? 'seed aleatória' : `seed ${form.seedValue || '—'}`;
  const advancedSummary = `${form.steps} passos · CFG ${formatCfg(form.cfg)} · ${samplerLabel(form.sampler, form.scheduler)} · ${seedSummary}`;

  return (
    <form className={styles.card} onSubmit={handleSubmit} noValidate>
      <div className={styles.header}>
        <div>
          <p className={styles.eyebrow}>{form.mode === 'img2img' ? 'Refino (img2img)' : 'Criação'}</p>
          <h2 className={styles.title}>
            {form.mode === 'img2img' ? 'Refine sua imagem' : 'Crie sua imagem'}
          </h2>
        </div>
        <p className={styles.subtitle}>Descreva a cena em inglês e ajuste o essencial.</p>
      </div>

      {form.mode === 'img2img' && form.sourceImageId && (
        <div className={styles.img2imgBanner}>
          {form.sourceImageUrl && (
            <img
              src={form.sourceImageUrl}
              alt="Imagem base para img2img"
              className={styles.img2imgThumb}
            />
          )}
          <div className={styles.img2imgBody}>
            <div className={styles.labelRow}>
              <span className={styles.label}>Imagem base ativa (img2img)</span>
              <button
                type="button"
                className={styles.linkButton}
                onClick={() =>
                  onChange({ mode: 'txt2img', sourceImageId: null, sourceImageUrl: null })
                }
              >
                Voltar para txt2img
              </button>
            </div>
            <label className={styles.img2imgSlider}>
              <span>
                Força de alteração (denoise):{' '}
                <strong>
                  {form.denoise.toLocaleString('pt-BR', {
                    minimumFractionDigits: 2,
                    maximumFractionDigits: 2,
                  })}
                </strong>
              </span>
              <input
                type="range"
                min={LIMITS.minImg2ImgDenoise}
                max={LIMITS.maxImg2ImgDenoise}
                step={0.05}
                value={form.denoise}
                onChange={(event) => onChange({ denoise: Number(event.target.value) })}
              />
            </label>
            <p className={styles.helpSubtle}>
              0,25–0,40 refina nitidez preservando a cena; 0,55+ cria variações maiores.
            </p>
          </div>
        </div>
      )}

      {/* ---------------------------------------------------------------- modelo */}
      <div className={styles.field}>
        <div className={styles.labelRow}>
          <label htmlFor="model" className={styles.label}>
            Modelo
          </label>
          <button
            type="button"
            className={styles.iconButton}
            onClick={() => void handleRefreshModels()}
            disabled={refreshingModels}
            title="Procurar novos modelos na pasta de checkpoints"
            aria-label="Atualizar lista de modelos"
          >
            <RefreshCwIcon
              width={15}
              height={15}
              className={refreshingModels ? styles.spinning : undefined}
            />
          </button>
        </div>

        {modelsError && (
          <div className={styles.inlineAlert} role="alert">
            <span>{modelsError}</span>
            <button
              type="button"
              className={styles.linkButton}
              onClick={() => void handleRefreshModels()}
            >
              Tentar novamente
            </button>
          </div>
        )}

        {!modelsLoaded && !modelsError && (
          <div className={styles.modelSkeleton}>
            <span className={styles.spinner} aria-hidden="true" />
            Procurando modelos na pasta de checkpoints…
          </div>
        )}

        {modelsLoaded && models.length === 0 && (
          <div className={styles.emptyModels}>
            <div className={styles.emptyModelsIcon} aria-hidden="true">
              <InfoIcon width={18} height={18} />
            </div>
            <div>
              <p className={styles.emptyModelsTitle}>Nenhum modelo instalado</p>
              <p className={styles.emptyModelsText}>
                Baixe os checkpoints recomendados (cerca de 2 GB cada) executando o comando
                abaixo no terminal. Depois, atualize a lista.
              </p>
              <code className={styles.command}>./scripts/download_models.sh</code>
              {modelsDir && (
                <p className={styles.emptyModelsPath}>
                  Pasta de checkpoints: <code>{modelsDir}</code>
                </p>
              )}
              <button
                type="button"
                className={styles.secondaryButton}
                onClick={() => void handleRefreshModels()}
                disabled={refreshingModels}
              >
                <RefreshCwIcon
                  width={15}
                  height={15}
                  className={refreshingModels ? styles.spinning : undefined}
                />
                {refreshingModels ? 'Atualizando…' : 'Atualizar lista'}
              </button>
            </div>
          </div>
        )}

        {modelsLoaded && models.length > 0 && supportedModels.length === 0 && (
          <div className={styles.emptyModels}>
            <div className={styles.emptyModelsIcon} aria-hidden="true">
              <InfoIcon width={18} height={18} />
            </div>
            <div>
              <p className={styles.emptyModelsTitle}>Nenhum modelo compatível</p>
              <p className={styles.emptyModelsText}>
                Encontramos apenas modelos de outras famílias. Nesta versão, a geração funciona
                com checkpoints Stable Diffusion 1.5.
              </p>
              <button
                type="button"
                className={styles.secondaryButton}
                onClick={() => void handleRefreshModels()}
                disabled={refreshingModels}
              >
                <RefreshCwIcon
                  width={15}
                  height={15}
                  className={refreshingModels ? styles.spinning : undefined}
                />
                Atualizar lista
              </button>
            </div>
          </div>
        )}

        {modelsLoaded && supportedModels.length > 0 && (
          <>
            <div className={styles.selectWrapper}>
              <select
                id="model"
                className={styles.select}
                value={selectedModel?.name ?? ''}
                onChange={(event) => onChange({ model: event.target.value })}
              >
                <optgroup label="Compatíveis com esta versão">
                  {supportedModels.map((model) => (
                    <option key={model.name} value={model.name}>
                      {friendlyModelName(model)}
                      {model.recommended ? ' ★ recomendado' : ''} · {model.name}
                    </option>
                  ))}
                </optgroup>
                {unsupportedModels.length > 0 && (
                  <optgroup label="Ainda não suportados">
                    {unsupportedModels.map((model) => (
                      <option key={model.name} value={model.name} disabled>
                        {model.display_name || model.name} · em breve
                      </option>
                    ))}
                  </optgroup>
                )}
              </select>
              <ChevronDownIcon width={18} height={18} className={styles.selectChevron} />
            </div>
            {selectedModel && (
              <>
                <p className={styles.modelMeta}>
                  <span className={styles.badge}>{familyLabel(selectedModel.family)}</span>
                  {selectedModel.recommended && (
                    <span className={`${styles.badge} ${styles.badgeAccent}`}>Recomendado</span>
                  )}
                  <span>{formatBytes(selectedModel.size_bytes)}</span>
                  <span className={styles.modelMetaName}>{selectedModel.name}</span>
                </p>
                {selectedModel.description && (
                  <p className={styles.help}>
                    {selectedModel.description}
                    {selectedModel.license ? ` Licença: ${selectedModel.license}.` : ''}
                  </p>
                )}
                {isSdxl && (
                  <div className={styles.sdxlHint}>
                    <span>
                      Checkpoint <strong>SDXL</strong>
                      {selectedModel.is_fast_model ? ' (Lightning / rápido)' : ''}: roda nativo em
                      1024 × 1024 com VAE tiled.
                    </span>
                    <button
                      type="button"
                      className={styles.linkButton}
                      onClick={applySdxlPreset}
                    >
                      Aplicar preset SDXL ({selectedModel.is_fast_model ? '6 passos, CFG 2' : '20 passos, CFG 6'})
                    </button>
                  </div>
                )}
              </>
            )}
            {unsupportedModels.length > 0 && (
              <p className={styles.helpSubtle}>
                {unsupportedModels.length === 1
                  ? '1 modelo de outra família aparece desativado nesta versão.'
                  : `${unsupportedModels.length} modelos de outras famílias aparecem desativados nesta versão.`}
              </p>
            )}
          </>
        )}
      </div>

      {/* ---------------------------------------------------------------- estilo */}
      <div className={styles.field}>
        <div className={styles.labelRow}>
          <label htmlFor="style" className={styles.label}>
            Estilo
          </label>
          <span className={styles.labelHint}>sufixo em inglês aplicado pelo servidor</span>
        </div>
        <div className={styles.selectWrapper}>
          <select
            id="style"
            className={styles.select}
            value={form.style}
            onChange={(event) => onChange({ style: event.target.value })}
          >
            {STYLE_OPTIONS.map((option) => (
              <option key={option.id} value={option.id}>
                {option.label}
              </option>
            ))}
          </select>
          <ChevronDownIcon width={18} height={18} className={styles.selectChevron} />
        </div>
        <p className={styles.help}>{selectedStyle.description}</p>
      </div>

      {/* ---------------------------------------------------------------- prompt */}
      <div className={styles.field}>
        <div className={styles.labelRow}>
          <label htmlFor="prompt" className={styles.label}>
            Prompt
          </label>
          <span
            className={`${styles.counter} ${promptLength >= LIMITS.maxPromptLength || longPrompt ? styles.counterWarning : ''}`}
          >
            {formatNumber(promptLength)} / {formatNumber(LIMITS.maxPromptLength)} · ~
            {estimateClipTokens(form.prompt)} tokens
          </span>
        </div>
        <textarea
          id="prompt"
          ref={promptRef}
          className={`${styles.textarea} ${showPromptError ? styles.inputError : ''}`}
          value={form.prompt}
          onChange={(event) => onChange({ prompt: event.target.value })}
          onKeyDown={handlePromptKeyDown}
          rows={5}
          maxLength={LIMITS.maxPromptLength}
          placeholder="Descreva em inglês a cena, o estilo, a iluminação e os detalhes. Ex.: medieval warrior wearing ornate golden armor, holding a flaming sword, dark atmospheric background, dramatic cinematic lighting, volumetric fog, highly detailed, sharp focus, fantasy concept art"
          aria-invalid={showPromptError}
          aria-describedby={showPromptError ? 'prompt-error' : 'prompt-help'}
        />
        <p id="prompt-help" className={longPrompt ? styles.warningText : styles.help}>
          {longPrompt
            ? `Prompt longo (~${estimateClipTokens(form.prompt)} tokens): o CLIP do SD 1.5 rende melhor até ~${LIMITS.clipTokenHint} tokens. Coloque o essencial no início.`
            : `O CLIP do SD 1.5 entende melhor em inglês e com até ~${LIMITS.clipTokenHint} tokens.`}
        </p>
        {showPromptError && (
          <p id="prompt-error" className={styles.error} role="alert">
            {errors.prompt}
          </p>
        )}
        <div className={styles.examples}>
          <span className={styles.examplesLabel}>
            <SparklesIcon width={13} height={13} />
            Exemplos
          </span>
          {PROMPT_EXAMPLES.map((example) => (
            <button
              key={example.label}
              type="button"
              className={styles.exampleChip}
              onClick={() => onChange({ prompt: example.prompt })}
              title={`${example.description}: ${example.prompt}`}
            >
              {example.label}
            </button>
          ))}
        </div>
        <div className={styles.builderToggleRow}>
          <button
            type="button"
            className={styles.linkButton}
            onClick={() => void handleResearch()}
            disabled={researching || !form.prompt.trim() || !serverOnline || tempest?.configured === false}
            title={
              tempest?.configured === false
                ? 'Configure SHADOW_TEMPEST_API_KEY no arquivo .env para usar a busca web Tempest-AI.'
                : 'Busca detalhes visuais do assunto na web via Tempest-AI (ex.: Goku of Dragon Ball anime)'
            }
          >
            {researching ? 'Pesquisando na Tempest-AI…' : 'Pesquisar na web (Tempest-AI)'}
          </button>
          <button
            type="button"
            className={styles.linkButton}
            onClick={() => setBuilderOpen((open) => !open)}
            aria-expanded={builderOpen}
          >
            {builderOpen ? 'Fechar construtor de prompt' : 'Construtor de prompt'}
          </button>
        </div>

        <label className={styles.tempestAutoRow}>
          <input
            type="checkbox"
            checked={form.webSearch}
            disabled={tempest?.configured === false}
            onChange={(event) => onChange({ webSearch: event.target.checked })}
          />
          <span>
            Pesquisar automaticamente na Tempest-AI ao gerar
            {tempest?.configured === false && (
              <span className={styles.helpSubtle}>
                {' '}
                (defina <code>SHADOW_TEMPEST_API_KEY</code> no <code>.env</code>)
              </span>
            )}
          </span>
        </label>

        {researchError && (
          <p className={styles.error} role="alert">
            {researchError}
          </p>
        )}

        {researchResult && (
          <div className={styles.researchCard}>
            <div className={styles.labelRow}>
              <span className={styles.label}>Referência visual (Tempest-AI)</span>
              <button
                type="button"
                className={styles.linkButton}
                onClick={() => setResearchResult(null)}
              >
                Fechar
              </button>
            </div>
            <p className={styles.help}>{researchResult.summary}</p>
            <p className={styles.builderPreview}>
              <span>Prompt sugerido:</span> {researchResult.enriched_prompt}
            </p>
            {researchResult.sources.length > 0 && (
              <ul className={styles.researchSources}>
                {researchResult.sources.map((src) => (
                  <li key={src.url}>
                    <a href={src.url} target="_blank" rel="noopener noreferrer">
                      {src.title}
                    </a>
                  </li>
                ))}
              </ul>
            )}
            <div className={styles.builderActions}>
              <button
                type="button"
                className={styles.primarySmall}
                onClick={applyResearchPrompt}
              >
                Aplicar ao prompt
              </button>
              <span className={styles.helpSubtle}>
                {researchResult.used_llm ? 'Sintetizado pelo LLM Tempest-AI' : 'Via SearXNG Tempest-AI'}
                {researchResult.cached ? ' · cache' : ''}
              </span>
            </div>
          </div>
        )}
        {builderOpen && (
          <div className={styles.builder}>
            <p className={styles.help}>
              Preencha os campos em português; os termos gerados vão em inglês. Escreva o
              assunto e os detalhes em inglês (ex.: <em>medieval warrior in golden armor</em>).
            </p>
            <label className={styles.builderField}>
              <span>Assunto e aparência</span>
              <input
                type="text"
                value={builder.subject}
                onChange={(event) =>
                  setBuilder((current) => ({ ...current, subject: event.target.value }))
                }
                placeholder="Ex.: medieval warrior wearing ornate golden armor"
              />
            </label>
            <label className={styles.builderField}>
              <span>Ação, pose ou detalhes</span>
              <input
                type="text"
                value={builder.details}
                onChange={(event) =>
                  setBuilder((current) => ({ ...current, details: event.target.value }))
                }
                placeholder="Ex.: holding a flaming sword, determined expression"
              />
            </label>
            <label className={styles.builderField}>
              <span>Cenário e fundo</span>
              <input
                type="text"
                value={builder.setting}
                onChange={(event) =>
                  setBuilder((current) => ({ ...current, setting: event.target.value }))
                }
                placeholder="Ex.: dark atmospheric background, ancient ruins"
              />
            </label>
            <div className={styles.twoColumns}>
              <label className={styles.builderField}>
                <span>Iluminação e clima</span>
                <select
                  value={builder.lighting}
                  onChange={(event) =>
                    setBuilder((current) => ({ ...current, lighting: event.target.value }))
                  }
                >
                  {BUILDER_LIGHTING.map(([value, label]) => (
                    <option key={value || 'auto'} value={value}>
                      {label}
                    </option>
                  ))}
                </select>
              </label>
              <label className={styles.builderField}>
                <span>Câmera / lente</span>
                <select
                  value={builder.camera}
                  onChange={(event) =>
                    setBuilder((current) => ({ ...current, camera: event.target.value }))
                  }
                >
                  {BUILDER_CAMERA.map(([value, label]) => (
                    <option key={value || 'auto'} value={value}>
                      {label}
                    </option>
                  ))}
                </select>
              </label>
            </div>
            <label className={styles.builderField}>
              <span>Acabamento e qualidade</span>
              <select
                value={builder.finish}
                onChange={(event) =>
                  setBuilder((current) => ({ ...current, finish: event.target.value }))
                }
              >
                {BUILDER_FINISH.map(([value, label]) => (
                  <option key={value || 'auto'} value={value}>
                    {label}
                  </option>
                ))}
              </select>
            </label>
            {builderPreview && (
              <p className={styles.builderPreview}>
                <span>Prévia:</span> {builderPreview}
              </p>
            )}
            <div className={styles.builderActions}>
              <button
                type="button"
                className={styles.primarySmall}
                onClick={applyBuilder}
                disabled={!builderPreview}
              >
                Aplicar ao prompt
              </button>
              <button
                type="button"
                className={styles.linkButton}
                onClick={() => setBuilder(EMPTY_BUILDER)}
              >
                Limpar campos
              </button>
            </div>
          </div>
        )}
      </div>

      {/* ---------------------------------------------------------------- resolução */}
      <fieldset className={styles.fieldset}>
        <legend className={styles.label}>Resolução base</legend>
        <div className={styles.resolutionGrid}>
          {RESOLUTION_PRESETS.map((preset) => {
            const selected = form.resolutionId === preset.id;
            const shape = aspectShape(preset.width, preset.height);
            return (
              <button
                key={preset.id}
                type="button"
                className={styles.resolutionCard}
                aria-pressed={selected}
                onClick={() => onChange({ resolutionId: preset.id })}
                title={`${preset.label} · ${preset.width} × ${preset.height} (${preset.hint})`}
              >
                <span className={styles.aspectFrame} aria-hidden="true">
                  <span
                    className={styles.aspectShape}
                    style={{ width: shape.width, height: shape.height }}
                  />
                </span>
                <span className={styles.resolutionText}>
                  <span className={styles.resolutionName}>{preset.label}</span>
                  <span className={styles.resolutionDims}>
                    {preset.width} × {preset.height}
                  </span>
                </span>
                {selected && (
                  <CheckIcon width={15} height={15} className={styles.cardCheck} aria-hidden="true" />
                )}
              </button>
            );
          })}

          <button
            type="button"
            className={`${styles.resolutionCard} ${styles.customCard}`}
            aria-pressed={isCustom}
            onClick={() => onChange({ resolutionId: CUSTOM_RESOLUTION_ID })}
            title="Defina largura e altura manualmente"
          >
            <span className={styles.aspectFrame} aria-hidden="true">
              <SlidersIcon width={16} height={16} />
            </span>
            <span className={styles.resolutionText}>
              <span className={styles.resolutionName}>Personalizado</span>
              <span className={styles.resolutionDims}>
                {isCustom
                  ? `${form.customWidth || '—'} × ${form.customHeight || '—'}`
                  : 'Largura e altura'}
              </span>
            </span>
            {isCustom && (
              <CheckIcon width={15} height={15} className={styles.cardCheck} aria-hidden="true" />
            )}
          </button>
        </div>

        {isCustom && (
          <div className={styles.customSize}>
            <div className={styles.sizeInputs}>
              <label className={styles.sizeField}>
                <span>Largura</span>
                <span className={styles.sizeInputWrap}>
                  <input
                    ref={customWidthRef}
                    type="number"
                    inputMode="numeric"
                    min={LIMITS.minDimension}
                    max={LIMITS.maxDimension}
                    step={LIMITS.dimensionStep}
                    value={form.customWidth}
                    onChange={(event) => onChange({ customWidth: event.target.value })}
                    className={hasSizeError ? styles.inputError : undefined}
                    aria-invalid={hasSizeError}
                    aria-describedby={hasSizeError ? 'size-error' : 'pixel-count'}
                  />
                  <span className={styles.unit}>px</span>
                </span>
              </label>
              <span className={styles.sizeTimes} aria-hidden="true">
                ×
              </span>
              <label className={styles.sizeField}>
                <span>Altura</span>
                <span className={styles.sizeInputWrap}>
                  <input
                    type="number"
                    inputMode="numeric"
                    min={LIMITS.minDimension}
                    max={LIMITS.maxDimension}
                    step={LIMITS.dimensionStep}
                    value={form.customHeight}
                    onChange={(event) => onChange({ customHeight: event.target.value })}
                    className={hasSizeError ? styles.inputError : undefined}
                    aria-invalid={hasSizeError}
                    aria-describedby={hasSizeError ? 'size-error' : 'pixel-count'}
                  />
                  <span className={styles.unit}>px</span>
                </span>
              </label>
            </div>
            <p
              id="pixel-count"
              className={`${styles.pixelCount} ${pixelProduct > LIMITS.maxPixels ? styles.pixelCountOver : ''}`}
            >
              {formatNumber(Number.isFinite(pixelProduct) && pixelProduct > 0 ? pixelProduct : 0)} de{' '}
              {formatNumber(LIMITS.maxPixels)} pixels
            </p>
            {hasSizeError && errors.size && (
              <p id="size-error" className={styles.error} role="alert">
                {errors.size}
              </p>
            )}
          </div>
        )}
        {!isCustom && hasSizeError && errors.size && (
          <p id="size-error" className={styles.error} role="alert">
            {errors.size}
          </p>
        )}
        <p className={styles.help}>
          Dimensões entre {LIMITS.minDimension} e {LIMITS.maxDimension} px, múltiplas de{' '}
          {LIMITS.dimensionStep}. O SD 1.5 rende melhor perto de 512–768 px; use o Hires fix para
          ampliar com mais detalhe.
        </p>
      </fieldset>

      {/* ---------------------------------------------------------------- qualidade */}
      <fieldset className={styles.fieldset}>
        <legend className={styles.label}>Qualidade</legend>
        <div className={styles.qualityGrid}>
          {QUALITY_PRESETS.map((preset) => {
            const selected = qualityPreset === preset.id;
            return (
              <button
                key={preset.id}
                type="button"
                className={styles.qualityCard}
                aria-pressed={selected}
                onClick={() => handleQualityPreset(preset.id)}
                title={`${preset.label}: ${preset.description}`}
              >
                <span className={styles.qualityName}>{preset.label}</span>
                <span className={styles.qualityDesc}>{preset.description}</span>
              </button>
            );
          })}
        </div>
        <p className={styles.qualitySummary}>
          Difusão: <strong>{plan.diffusionWidth} × {plan.diffusionHeight}</strong> px → Saída:{' '}
          <strong>{plan.outputWidth} × {plan.outputHeight}</strong> px
          {form.hiresFix &&
            ` · Hires ${formatScale(form.hiresScale)} (${form.hiresMode === 'latent' ? 'latente' : hasUpscaler ? 'pixel-space' : 'latente'})`}
          {form.detailEnhance !== 'off' &&
            ` · Realce ${form.detailEnhance === 'strong' ? 'forte' : 'suave'}`}
          {form.upscaleFactor > 0 &&
            ` · Upscale ${form.upscaleFactor}×${form.upscaler ? ` (${form.upscaler})` : defaultUpscaler ? ` (${defaultUpscaler})` : ''}`}
        </p>
        <div className={styles.twoColumns}>
          <div className={styles.field}>
            <label htmlFor="detail-enhance" className={styles.label}>
              Realce de detalhes
            </label>
            <div className={styles.selectWrapper}>
              <select
                id="detail-enhance"
                className={styles.select}
                value={form.detailEnhance}
                onChange={(event) =>
                  onChange({ detailEnhance: event.target.value as DetailEnhanceMode })
                }
              >
                {DETAIL_ENHANCE_OPTIONS.map((option) => (
                  <option key={option.value} value={option.value}>
                    {option.label}
                  </option>
                ))}
              </select>
              <ChevronDownIcon width={18} height={18} className={styles.selectChevron} />
            </div>
          </div>
          <label className={`${styles.checkboxRow} ${styles.sharpenToggle}`}>
            <input
              type="checkbox"
              checked={form.sharpen}
              onChange={(event) => onChange({ sharpen: event.target.checked })}
            />
            <span>
              <strong>Nitidez final sutil</strong>
              <span className={styles.helpSubtle}>Unsharp leve após salvar</span>
            </span>
          </label>
        </div>
        <div className={styles.estimateBar} data-risk={estimate.risk}>
          <span>
            Estimativa: <strong>~{formatDuration(estimate.estimatedSeconds)}</strong> · ~
            {estimate.estimatedVramGb.toLocaleString('pt-BR', { maximumFractionDigits: 1 })} GB VRAM · ~
            {estimate.estimatedRamGb.toLocaleString('pt-BR', { maximumFractionDigits: 1 })} GB RAM
          </span>
          <span className={styles.profileTag}>
            {limits.profile === 'low' ? 'Perfil 6 GB / 8 GB' : 'Perfil balanceado'}
          </span>
        </div>
        {warnings.length > 0 && (
          <div className={styles.warningsList} role="status">
            {warnings.map((warning) => (
              <p key={warning} className={styles.warningText}>
                {warning}
              </p>
            ))}
          </div>
        )}
        {form.upscaleFactor > 0 && !hasUpscaler && (
          <p className={styles.warningText}>
            Nenhum modelo de upscale instalado. Rode <code>./scripts/download_models.sh</code>{' '}
            ou desative o upscale.
          </p>
        )}
        {errors.hires && (
          <p className={styles.error} role="alert">
            {errors.hires}
          </p>
        )}
        {errors.steps && (
          <p className={styles.error} role="alert">
            {errors.steps}
          </p>
        )}
        {errors.cfg && (
          <p className={styles.error} role="alert">
            {errors.cfg}
          </p>
        )}
      </fieldset>

      {/* ---------------------------------------------------------------- quantidade */}
      <div className={styles.field}>
        <span className={styles.label} id="count-label">
          Quantidade de imagens
        </span>
        <div className={styles.countRow}>
          <div className={styles.stepper} role="group" aria-labelledby="count-label">
            <button
              type="button"
              className={styles.stepButton}
              onClick={() => onChange({ count: Math.max(1, form.count - 1) })}
              disabled={form.count <= 1}
              aria-label="Diminuir quantidade de imagens"
            >
              <MinusIcon width={16} height={16} />
            </button>
            <span className={styles.stepValue} aria-live="polite">
              {form.count}
            </span>
            <button
              type="button"
              className={styles.stepButton}
              onClick={() => onChange({ count: Math.min(LIMITS.maxImagesPerJob, form.count + 1) })}
              disabled={form.count >= LIMITS.maxImagesPerJob}
              aria-label="Aumentar quantidade de imagens"
            >
              <PlusIcon width={16} height={16} />
            </button>
          </div>
          <p className={styles.inlineHelp}>
            {form.count === 1
              ? 'Uma imagem por geração.'
              : `${form.count} imagens em sequência, com seeds consecutivas (variações).`}
          </p>
        </div>
        {errors.count && (
          <p className={styles.error} role="alert">
            {errors.count}
          </p>
        )}
      </div>

      {/* ---------------------------------------------------------------- avançado */}
      <div className={styles.advanced}>
        <button
          type="button"
          className={styles.advancedToggle}
          onClick={() => onChange({ advancedOpen: !form.advancedOpen })}
          aria-expanded={form.advancedOpen}
          aria-controls="advanced-settings"
        >
          <span className={styles.advancedIcon} aria-hidden="true">
            <SlidersIcon width={17} height={17} />
          </span>
          <span className={styles.advancedHeading}>
            <span className={styles.advancedTitle}>Configurações avançadas</span>
            <span className={styles.advancedSummary}>{advancedSummary}</span>
          </span>
          <ChevronDownIcon
            width={19}
            height={19}
            className={`${styles.chevron} ${form.advancedOpen ? styles.chevronOpen : ''}`}
            aria-hidden="true"
          />
        </button>

        <div
          id="advanced-settings"
          className={styles.advancedBody}
          data-open={form.advancedOpen}
          inert={!form.advancedOpen}
        >
          <div className={styles.advancedClip}>
            <div className={styles.advancedContent}>
              <div className={styles.field}>
                <div className={styles.labelRow}>
                  <label htmlFor="negative-prompt" className={styles.label}>
                    Prompt negativo
                  </label>
                  <span className={styles.counter}>
                    {formatNumber(negativeLength)} / {formatNumber(LIMITS.maxNegativePromptLength)}
                  </span>
                </div>
                <textarea
                  id="negative-prompt"
                  className={`${styles.textarea} ${styles.textareaSmall} ${showNegativeError ? styles.inputError : ''}`}
                  value={form.negativePrompt}
                  onChange={(event) => onChange({ negativePrompt: event.target.value })}
                  rows={3}
                  maxLength={LIMITS.maxNegativePromptLength}
                  placeholder="O que deve ser evitado? Ex.: low quality, blurry, bad anatomy, watermark"
                  aria-invalid={showNegativeError}
                />
                {showNegativeError && (
                  <p className={styles.error} role="alert">
                    {errors.negativePrompt}
                  </p>
                )}
                <div className={styles.fieldFooter}>
                  <span className={styles.help}>
                    Em inglês ajuda mais. O estilo escolhido adiciona termos extras
                    automaticamente.
                  </span>
                  <span className={styles.inlineActions}>
                    {form.negativePrompt && (
                      <button
                        type="button"
                        className={styles.linkButton}
                        onClick={() => onChange({ negativePrompt: '' })}
                      >
                        Limpar
                      </button>
                    )}
                    {form.negativePrompt !== DEFAULT_NEGATIVE_PROMPT && (
                      <button
                        type="button"
                        className={styles.linkButton}
                        onClick={() => onChange({ negativePrompt: DEFAULT_NEGATIVE_PROMPT })}
                      >
                        Usar sugestão
                      </button>
                    )}
                  </span>
                </div>
                {embeddings.length > 0 && (
                  <div className={styles.examples}>
                    <span className={styles.examplesLabel}>Embeddings:</span>
                    {embeddings.map((emb) => (
                      <button
                        key={emb.name}
                        type="button"
                        className={styles.exampleChip}
                        onClick={() => insertEmbedding(emb.name)}
                        title={emb.description ?? `Inserir embedding ${emb.name}`}
                      >
                        + {emb.display_name}
                      </button>
                    ))}
                  </div>
                )}
              </div>

              <div className={styles.twoColumns}>
                <div className={styles.sliderField}>
                  <div className={styles.labelRow}>
                    <label htmlFor="steps" className={styles.label}>
                      Passos
                    </label>
                    <output htmlFor="steps" className={styles.valuePill}>
                      {form.steps}
                    </output>
                  </div>
                  <input
                    id="steps"
                    type="range"
                    min={LIMITS.minSteps}
                    max={limits.max_steps}
                    step={1}
                    value={Math.min(form.steps, limits.max_steps)}
                    onChange={(event) => onChange({ steps: Number(event.target.value) })}
                    className={styles.slider}
                    style={{ '--fill': stepsFill } as CSSProperties}
                    aria-valuetext={`${form.steps} passos`}
                  />
                  <div className={styles.rangeLabels}>
                    <span>1</span>
                    <span>{limits.max_steps}</span>
                  </div>
                  <p className={styles.help}>Padrão: 20 passos. Acima de 30 raramente compensa o tempo.</p>
                </div>

                <div className={styles.sliderField}>
                  <div className={styles.labelRow}>
                    <label htmlFor="cfg" className={styles.label}>
                      CFG Scale
                    </label>
                    <output htmlFor="cfg" className={styles.valuePill}>
                      {formatCfg(form.cfg)}
                    </output>
                  </div>
                  <input
                    id="cfg"
                    type="range"
                    min={LIMITS.minCfg}
                    max={limits.max_cfg}
                    step={0.5}
                    value={Math.min(form.cfg, limits.max_cfg)}
                    onChange={(event) => onChange({ cfg: Number(event.target.value) })}
                    className={styles.slider}
                    style={{ '--fill': cfgFill } as CSSProperties}
                    aria-valuetext={`CFG ${formatCfg(form.cfg)}`}
                  />
                  <div className={styles.rangeLabels}>
                    <span>{LIMITS.minCfg}</span>
                    <span>{limits.max_cfg}</span>
                  </div>
                  <p className={styles.help}>Obediência ao prompt. 6 a 8 é o ideal; acima de 9 avisa.</p>
                </div>
              </div>

              <div className={styles.twoColumns}>
                <div className={styles.field}>
                  <label htmlFor="sampler" className={styles.label}>
                    Amostrador
                  </label>
                  <div className={styles.selectWrapper}>
                    <select
                      id="sampler"
                      className={styles.select}
                      value={form.sampler}
                      onChange={(event) => onChange({ sampler: event.target.value })}
                    >
                      {SAMPLER_OPTIONS.map((option) => (
                        <option key={option.value} value={option.value}>
                          {option.label}
                        </option>
                      ))}
                    </select>
                    <ChevronDownIcon width={18} height={18} className={styles.selectChevron} />
                  </div>
                </div>
                <div className={styles.field}>
                  <label htmlFor="scheduler" className={styles.label}>
                    Agendador
                  </label>
                  <div className={styles.selectWrapper}>
                    <select
                      id="scheduler"
                      className={styles.select}
                      value={form.scheduler}
                      onChange={(event) => onChange({ scheduler: event.target.value })}
                    >
                      {SCHEDULER_OPTIONS.map((option) => (
                        <option key={option.value} value={option.value}>
                          {option.label}
                        </option>
                      ))}
                    </select>
                    <ChevronDownIcon width={18} height={18} className={styles.selectChevron} />
                  </div>
                </div>
              </div>
              {errors.sampling && (
                <p className={styles.error} role="alert">
                  {errors.sampling}
                </p>
              )}

              <div className={styles.twoColumns}>
                <div className={styles.field}>
                  <label htmlFor="clip-skip" className={styles.label}>
                    Clip Skip
                  </label>
                  <div className={styles.selectWrapper}>
                    <select
                      id="clip-skip"
                      className={styles.select}
                      value={form.clipSkip}
                      onChange={(event) => onChange({ clipSkip: Number(event.target.value) })}
                    >
                      {Array.from(
                        { length: LIMITS.maxClipSkip - LIMITS.minClipSkip + 1 },
                        (_, index) => LIMITS.minClipSkip + index,
                      ).map((value) => (
                        <option key={value} value={value}>
                          {value}
                          {value === 1 ? ' (padrão)' : value === 2 ? ' (anime/ilustração)' : ''}
                        </option>
                      ))}
                    </select>
                    <ChevronDownIcon width={18} height={18} className={styles.selectChevron} />
                  </div>
                </div>
                <div className={styles.field}>
                  <label htmlFor="vae" className={styles.label}>
                    VAE
                  </label>
                  <div className={styles.selectWrapper}>
                    <select
                      id="vae"
                      className={styles.select}
                      value={form.vae}
                      onChange={(event) => onChange({ vae: event.target.value })}
                    >
                      <option value="auto">
                        Automático{defaultVae ? ` (${defaultVae})` : ' (embutido)'}
                      </option>
                      <option value={EMBEDDED_VAE}>Embutido no checkpoint</option>
                      {vaes.map((asset) => (
                        <option key={asset.name} value={asset.name}>
                          {asset.display_name}
                          {asset.recommended ? ' ★' : ''} · {asset.name}
                        </option>
                      ))}
                      {!vaeKnown && (
                        <option value={form.vae}>{form.vae} (não instalado)</option>
                      )}
                    </select>
                    <ChevronDownIcon width={18} height={18} className={styles.selectChevron} />
                  </div>
                </div>
              </div>
              <p className={styles.helpSubtle}>
                O VAE dedicado melhora cor e contraste. Clip Skip 2 costuma ajudar modelos de
                anime/ilustração.
              </p>

              <div className={styles.subsection}>
                <label className={styles.checkboxRow}>
                  <input
                    type="checkbox"
                    checked={form.hiresFix}
                    onChange={(event) => onChange({ hiresFix: event.target.checked })}
                  />
                  <span>
                    <strong>Hires fix</strong>
                    <span className={styles.help}>
                      Segunda passada latente: gera na resolução nativa e refina ampliando.
                    </span>
                  </span>
                </label>
                {form.hiresFix && (
                  <>
                    <div className={styles.twoColumns}>
                      <div className={styles.sliderField}>
                        <div className={styles.labelRow}>
                          <label htmlFor="hires-scale" className={styles.label}>
                            Escala do Hires
                          </label>
                          <output htmlFor="hires-scale" className={styles.valuePill}>
                            {formatScale(form.hiresScale)}
                          </output>
                        </div>
                        <input
                          id="hires-scale"
                          type="range"
                          min={LIMITS.minHiresScale}
                          max={LIMITS.maxHiresScale}
                          step={0.05}
                          value={form.hiresScale}
                          onChange={(event) =>
                            onChange({ hiresScale: Number(event.target.value) })
                          }
                          className={styles.slider}
                          style={{ '--fill': hiresScaleFill } as CSSProperties}
                        />
                        <div className={styles.rangeLabels}>
                          <span>{LIMITS.minHiresScale}×</span>
                          <span>{LIMITS.maxHiresScale}×</span>
                        </div>
                      </div>
                      <div className={styles.sliderField}>
                        <div className={styles.labelRow}>
                          <label htmlFor="hires-denoise" className={styles.label}>
                            Denoise do refino
                          </label>
                          <output htmlFor="hires-denoise" className={styles.valuePill}>
                            {form.hiresDenoise.toLocaleString('pt-BR', {
                              minimumFractionDigits: 2,
                              maximumFractionDigits: 2,
                            })}
                          </output>
                        </div>
                        <input
                          id="hires-denoise"
                          type="range"
                          min={LIMITS.minHiresDenoise}
                          max={LIMITS.maxHiresDenoise}
                          step={0.05}
                          value={form.hiresDenoise}
                          onChange={(event) =>
                            onChange({ hiresDenoise: Number(event.target.value) })
                          }
                          className={styles.slider}
                          style={{ '--fill': hiresDenoiseFill } as CSSProperties}
                        />
                        <div className={styles.rangeLabels}>
                          <span>{LIMITS.minHiresDenoise}</span>
                          <span>{LIMITS.maxHiresDenoise}</span>
                        </div>
                      </div>
                    </div>
                    <div className={styles.twoColumns}>
                      <div className={styles.compactField}>
                        <label htmlFor="hires-steps" className={styles.label}>
                          Passos do refino
                        </label>
                        <input
                          id="hires-steps"
                          type="number"
                          min={LIMITS.minSteps}
                          max={limits.max_hires_steps}
                          step={1}
                          value={form.hiresSteps}
                          onChange={(event) =>
                            onChange({
                              hiresSteps: Math.min(
                                limits.max_hires_steps,
                                Math.max(
                                  LIMITS.minSteps,
                                  Number.isFinite(Number(event.target.value))
                                    ? Math.round(Number(event.target.value))
                                    : LIMITS.defaultHiresSteps,
                                ),
                              ),
                            })
                          }
                          className={styles.numberInput}
                        />
                        <span className={styles.help}>Recomendado: 10 a 12 (máx. {limits.max_hires_steps}).</span>
                      </div>
                      <div className={styles.field}>
                        <label htmlFor="hires-mode" className={styles.label}>
                          Modo do Hires
                        </label>
                        <div className={styles.selectWrapper}>
                          <select
                            id="hires-mode"
                            className={styles.select}
                            value={form.hiresMode}
                            onChange={(event) =>
                              onChange({ hiresMode: event.target.value as HiresMode })
                            }
                          >
                            {HIRES_MODE_OPTIONS.map((option) => (
                              <option key={option.value} value={option.value}>
                                {option.label}
                              </option>
                            ))}
                          </select>
                          <ChevronDownIcon width={18} height={18} className={styles.selectChevron} />
                        </div>
                      </div>
                    </div>
                  </>
                )}
              </div>

              <div className={styles.subsection}>
                <div className={styles.twoColumns}>
                  <div className={styles.field}>
                    <label htmlFor="upscale-factor" className={styles.label}>
                      Upscale com modelo
                    </label>
                    <div className={styles.selectWrapper}>
                      <select
                        id="upscale-factor"
                        className={styles.select}
                        value={form.upscaleFactor}
                        onChange={(event) => {
                          const factor = Number(event.target.value);
                          onChange({
                            upscaleFactor: factor,
                            upscaler: factor > 0 ? form.upscaler : '',
                          });
                        }}
                      >
                        <option value={0}>Desligado</option>
                        <option value={2} disabled={!hasUpscaler}>
                          2× (Real-ESRGAN)
                        </option>
                        <option value={4} disabled={!hasUpscaler}>
                          4× (Real-ESRGAN)
                        </option>
                      </select>
                      <ChevronDownIcon width={18} height={18} className={styles.selectChevron} />
                    </div>
                  </div>
                  {form.upscaleFactor > 0 && (
                    <div className={styles.field}>
                      <label htmlFor="upscaler" className={styles.label}>
                        Modelo de upscale
                      </label>
                      <div className={styles.selectWrapper}>
                        <select
                          id="upscaler"
                          className={styles.select}
                          value={form.upscaler}
                          onChange={(event) => onChange({ upscaler: event.target.value })}
                        >
                          <option value="">
                            Automático{defaultUpscaler ? ` (${defaultUpscaler})` : ''}
                          </option>
                          {upscalers.map((asset) => (
                            <option key={asset.name} value={asset.name}>
                              {asset.display_name}
                              {asset.recommended ? ' ★' : ''} · {asset.name}
                            </option>
                          ))}
                          {!upscalerKnown && (
                            <option value={form.upscaler}>
                              {form.upscaler} (não instalado)
                            </option>
                          )}
                        </select>
                        <ChevronDownIcon width={18} height={18} className={styles.selectChevron} />
                      </div>
                    </div>
                  )}
                </div>
                <p className={styles.help}>
                  O upscale roda após o Hires e ajusta a saída dentro de {limits.max_output_dimension} px
                  para caber com folga em 6 GB de VRAM / 8 GB de RAM.
                </p>
              </div>

              <div className={styles.field}>
                <div className={styles.labelRow}>
                  <span className={styles.label}>LoRAs</span>
                  <span className={styles.labelHint}>
                    {form.loras.length} de {LIMITS.maxLoras}
                  </span>
                </div>
                {loras.length === 0 && (
                  <p className={styles.help}>Nenhum LoRA instalado em models/loras.</p>
                )}
                {loras.length > 0 && (
                  <>
                    {form.loras.length > 0 && (
                      <div className={styles.loraList}>
                        {form.loras.map((lora, index) => {
                          const asset = loras.find((item) => item.name === lora.name);
                          return (
                            <div key={lora.name} className={styles.loraRow}>
                              <div className={styles.loraHead}>
                                <span className={styles.loraName} title={lora.name}>
                                  {asset?.display_name || lora.name}
                                </span>
                                <button
                                  type="button"
                                  className={styles.iconButton}
                                  onClick={() => removeLora(index)}
                                  title="Remover LoRA"
                                  aria-label={`Remover LoRA ${lora.name}`}
                                >
                                  <TrashIcon width={14} height={14} />
                                </button>
                              </div>
                              <div className={styles.loraStrengths}>
                                <label>
                                  <span>Modelo</span>
                                  <input
                                    type="number"
                                    min={0}
                                    max={LIMITS.maxLoraStrength}
                                    step={0.05}
                                    value={lora.strengthModel}
                                    onChange={(event) =>
                                      updateLora(index, {
                                        strengthModel: clampLoraStrength(Number(event.target.value)),
                                      })
                                    }
                                  />
                                </label>
                                <label>
                                  <span>CLIP</span>
                                  <input
                                    type="number"
                                    min={0}
                                    max={LIMITS.maxLoraStrength}
                                    step={0.05}
                                    value={lora.strengthClip}
                                    onChange={(event) =>
                                      updateLora(index, {
                                        strengthClip: clampLoraStrength(Number(event.target.value)),
                                      })
                                    }
                                  />
                                </label>
                              </div>
                            </div>
                          );
                        })}
                      </div>
                    )}
                    {form.loras.length < LIMITS.maxLoras && availableLoras.length > 0 && (
                      <div className={styles.selectWrapper}>
                        <select
                          id="add-lora"
                          className={styles.select}
                          value=""
                          onChange={(event) => addLora(event.target.value)}
                          aria-label="Adicionar LoRA"
                        >
                          <option value="">Adicionar LoRA…</option>
                          {availableLoras.map((asset) => (
                            <option key={asset.name} value={asset.name}>
                              {asset.display_name} · {asset.name}
                            </option>
                          ))}
                        </select>
                        <ChevronDownIcon
                          width={18}
                          height={18}
                          className={styles.selectChevron}
                        />
                      </div>
                    )}
                  </>
                )}
                {errors.loras && (
                  <p className={styles.error} role="alert">
                    {errors.loras}
                  </p>
                )}
                <p className={styles.helpSubtle}>
                  Forças entre 0 e 1,5. Evite combinar vários LoRAs fortes para não saturar.
                </p>
              </div>

              <div className={styles.seedField}>
                <div className={styles.labelRow}>
                  <span className={styles.label} id="seed-label">
                    Seed
                  </span>
                  <span className={styles.labelHint}>reprodutibilidade</span>
                </div>
                <div className={styles.seedRow}>
                  <div className={styles.segmented} role="group" aria-labelledby="seed-label">
                    <button
                      type="button"
                      className={styles.segment}
                      aria-pressed={form.seedMode === 'random'}
                      onClick={() => onChange({ seedMode: 'random' })}
                    >
                      <DiceIcon width={15} height={15} aria-hidden="true" />
                      Aleatória
                    </button>
                    <button
                      type="button"
                      className={styles.segment}
                      aria-pressed={form.seedMode === 'fixed'}
                      onClick={() => onChange({ seedMode: 'fixed' })}
                    >
                      # Fixa
                    </button>
                  </div>
                  {form.seedMode === 'fixed' && (
                    <div className={styles.seedInputWrap}>
                      <input
                        ref={seedRef}
                        id="seed"
                        className={`${styles.seedInput} ${showSeedError ? styles.inputError : ''}`}
                        type="text"
                        inputMode="numeric"
                        autoComplete="off"
                        spellCheck={false}
                        placeholder="Ex.: 42"
                        value={form.seedValue}
                        onChange={(event) =>
                          onChange({
                            seedValue: event.target.value.replace(/\D/g, '').slice(0, 10),
                          })
                        }
                        aria-invalid={showSeedError}
                        aria-describedby={showSeedError ? 'seed-error' : 'seed-help'}
                      />
                      <button
                        type="button"
                        className={styles.diceButton}
                        onClick={() => onChange({ seedValue: String(pickSeed()) })}
                        title="Sortear uma seed"
                        aria-label="Sortear uma seed aleatória"
                      >
                        <DiceIcon width={17} height={17} />
                      </button>
                    </div>
                  )}
                </div>
                {showSeedError ? (
                  <p id="seed-error" className={styles.error} role="alert">
                    {errors.seed}
                  </p>
                ) : (
                  <p id="seed-help" className={styles.help}>
                    {form.seedMode === 'random'
                      ? 'Uma seed aleatória será sorteada e ficará visível nos detalhes da imagem.'
                      : form.count > 1
                        ? 'As imagens usarão seeds consecutivas a partir deste número.'
                        : 'A mesma seed, com os mesmos parâmetros, reproduz a mesma imagem.'}
                  </p>
                )}
              </div>
            </div>
          </div>
        </div>
      </div>

      {/* ---------------------------------------------------------------- ação */}
      <div className={styles.submitArea}>
        <button
          type="submit"
          className={styles.generateButton}
          disabled={submitBlocker.disabled}
          aria-busy={submitting}
        >
          {submitting || activeJob ? (
            <span className={styles.spinner} aria-hidden="true" />
          ) : (
            <SparklesIcon width={19} height={19} aria-hidden="true" />
          )}
          {submitting
            ? 'Enviando…'
            : activeJob
              ? activeJob.status === 'queued'
                ? 'Na fila…'
                : 'Gerando…'
              : 'Gerar imagem'}
        </button>
        <p
          className={`${styles.submitHint} ${submitBlocker.warning ? styles.submitHintWarning : ''}`}
          role={submitBlocker.warning ? 'status' : undefined}
        >
          {submitBlocker.hint}
        </p>
      </div>

      <p className={styles.roadmap}>
        <InfoIcon width={14} height={14} aria-hidden="true" />
        Dica: mantenha prompts em inglês, use seed fixa para comparar e experimente os presets de
        estilo e qualidade. Em breve: img2img, inpainting e ControlNet.
      </p>
    </form>
  );
}
