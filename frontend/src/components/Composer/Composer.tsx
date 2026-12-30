import {
  useCallback,
  useMemo,
  useRef,
  useState,
  type CSSProperties,
  type FormEvent,
  type KeyboardEvent,
} from 'react';
import {
  CUSTOM_RESOLUTION_ID,
  DEFAULT_NEGATIVE_PROMPT,
  LIMITS,
  PROMPT_EXAMPLES,
  RESOLUTION_PRESETS,
} from '../../lib/constants';
import {
  buildGenerationRequest,
  type ComposerForm,
  resolveDimensions,
} from '../../lib/form';
import {
  familyLabel,
  formatBytes,
  formatNumber,
  friendlyModelName,
} from '../../lib/format';
import { validateForm } from '../../lib/validation';
import type { GenerationOut, GenerationRequest, ModelInfo } from '../../types';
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
  engineOnline: boolean;
  serverOnline: boolean;
  activeJob: GenerationOut | null;
  submitting: boolean;
  onGenerate: (payload: GenerationRequest) => Promise<GenerationOut | null>;
  onRefreshModels: () => Promise<boolean>;
}

function formatCfg(value: number): string {
  return value.toLocaleString('pt-BR', { maximumFractionDigits: 2 });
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

export function Composer({
  form,
  onChange,
  models,
  modelsLoaded,
  modelsError,
  modelsDir,
  engineOnline,
  serverOnline,
  activeJob,
  submitting,
  onGenerate,
  onRefreshModels,
}: ComposerProps) {
  const [attempted, setAttempted] = useState(false);
  const [refreshingModels, setRefreshingModels] = useState(false);
  const promptRef = useRef<HTMLTextAreaElement>(null);
  const customWidthRef = useRef<HTMLInputElement>(null);
  const seedRef = useRef<HTMLInputElement>(null);

  const supportedModels = useMemo(() => models.filter((model) => model.supported), [models]);
  const unsupportedModels = useMemo(() => models.filter((model) => !model.supported), [models]);
  const selectedModel = useMemo(
    () => supportedModels.find((model) => model.name === form.model) ?? supportedModels[0] ?? null,
    [supportedModels, form.model],
  );

  const errors = useMemo(() => validateForm(form), [form]);
  const isCustom = form.resolutionId === CUSTOM_RESOLUTION_ID;
  const { width, height } = resolveDimensions(form);
  const pixelProduct = width * height;
  const hasSizeError = Boolean(errors.size);
  const showPromptError = Boolean(errors.prompt) && attempted;
  const showSeedError = Boolean(errors.seed);
  const showNegativeError = Boolean(errors.negativePrompt);
  const promptLength = form.prompt.length;
  const negativeLength = form.negativePrompt.length;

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
    const currentErrors = validateForm(form);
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
    await onGenerate(buildGenerationRequest(form));
  }, [form, onGenerate, submitBlocker.disabled]);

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

  const stepsFill = `${((form.steps - LIMITS.minSteps) / (LIMITS.maxSteps - LIMITS.minSteps)) * 100}%`;
  const cfgFill = `${((form.cfg - LIMITS.minCfg) / (LIMITS.maxCfg - LIMITS.minCfg)) * 100}%`;
  const seedSummary =
    form.seedMode === 'random' ? 'seed aleatória' : `seed ${form.seedValue || '—'}`;
  const advancedSummary = `${form.steps} passos · CFG ${formatCfg(form.cfg)} · ${seedSummary}`;

  return (
    <form className={styles.card} onSubmit={handleSubmit} noValidate>
      <div className={styles.header}>
        <div>
          <p className={styles.eyebrow}>Criação</p>
          <h2 className={styles.title}>Crie sua imagem</h2>
        </div>
        <p className={styles.subtitle}>Descreva a cena e ajuste o essencial.</p>
      </div>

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
                Baixe o Stable Diffusion 1.5 (cerca de 4 GB) executando o comando abaixo no
                terminal. Depois, atualize a lista.
              </p>
              <code className={styles.command}>./scripts/download_model.sh</code>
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
                      {friendlyModelName(model)} · {model.name}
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
              <p className={styles.help}>
                {familyLabel(selectedModel.family)} · {formatBytes(selectedModel.size_bytes)} ·{' '}
                {selectedModel.name}
              </p>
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

      {/* ---------------------------------------------------------------- prompt */}
      <div className={styles.field}>
        <div className={styles.labelRow}>
          <label htmlFor="prompt" className={styles.label}>
            Prompt
          </label>
          <span
            className={`${styles.counter} ${promptLength >= LIMITS.maxPromptLength ? styles.counterLimit : ''}`}
          >
            {formatNumber(promptLength)} / {formatNumber(LIMITS.maxPromptLength)}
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
          placeholder="Descreva a cena, o estilo, a iluminação e os detalhes que você imagina. Ex.: Crie um guerreiro medieval utilizando uma armadura dourada, segurando uma espada flamejante, em um cenário sombrio."
          aria-invalid={showPromptError}
          aria-describedby={showPromptError ? 'prompt-error' : undefined}
        />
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
              title={example.prompt}
            >
              {example.label}
            </button>
          ))}
        </div>
      </div>

      {/* ---------------------------------------------------------------- resolução */}
      <fieldset className={styles.fieldset}>
        <legend className={styles.label}>Resolução</legend>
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
        <p className={styles.help}>
          Dimensões entre {LIMITS.minDimension} e {LIMITS.maxDimension} px, múltiplas de{' '}
          {LIMITS.dimensionStep}. Limite de 1 megapixel para manter a geração estável em GPUs de
          6 GB.
        </p>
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
              : `${form.count} imagens em sequência, com seeds consecutivas.`}
          </p>
        </div>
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
                  placeholder="O que deve ser evitado? Ex.: baixa qualidade, borrado, deformado, texto, marca d’água"
                  aria-invalid={showNegativeError}
                />
                {showNegativeError && (
                  <p className={styles.error} role="alert">
                    {errors.negativePrompt}
                  </p>
                )}
                <div className={styles.fieldFooter}>
                  <span className={styles.help}>Ajuda a afastar elementos indesejados.</span>
                  {!form.negativePrompt && (
                    <button
                      type="button"
                      className={styles.linkButton}
                      onClick={() => onChange({ negativePrompt: DEFAULT_NEGATIVE_PROMPT })}
                    >
                      Usar sugestão
                    </button>
                  )}
                </div>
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
                    max={LIMITS.maxSteps}
                    step={1}
                    value={form.steps}
                    onChange={(event) => onChange({ steps: Number(event.target.value) })}
                    className={styles.slider}
                    style={{ '--fill': stepsFill } as CSSProperties}
                    aria-valuetext={`${form.steps} passos`}
                  />
                  <div className={styles.rangeLabels}>
                    <span>1</span>
                    <span>{LIMITS.maxSteps}</span>
                  </div>
                  <p className={styles.help}>Mais passos refinam detalhes, mas levam mais tempo.</p>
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
                    max={LIMITS.maxCfg}
                    step={0.5}
                    value={form.cfg}
                    onChange={(event) => onChange({ cfg: Number(event.target.value) })}
                    className={styles.slider}
                    style={{ '--fill': cfgFill } as CSSProperties}
                    aria-valuetext={`CFG ${formatCfg(form.cfg)}`}
                  />
                  <div className={styles.rangeLabels}>
                    <span>{LIMITS.minCfg}</span>
                    <span>{LIMITS.maxCfg}</span>
                  </div>
                  <p className={styles.help}>Obediência ao prompt. 6 a 8 costuma funcionar bem.</p>
                </div>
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
        Em breve: img2img, inpainting, ControlNet, LoRAs e upscaling.
      </p>
    </form>
  );
}
