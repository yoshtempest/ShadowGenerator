import { useEffect, useState } from 'react';
import type { GenerationOut, ImageOut } from '../../types';
import { STAGE_HINTS, STAGE_LABELS } from '../../lib/constants';
import { formatClock, formatDuration, formatPercent, truncate } from '../../lib/format';
import { imageMetaItems } from '../../lib/metadata';
import {
  DownloadIcon,
  ExpandIcon,
  ImageIcon,
  RotateCcwIcon,
  SparklesIcon,
  StopIcon,
  TrashIcon,
} from '../Icons';
import styles from './Viewer.module.css';

interface ViewerProps {
  activeJob: GenerationOut | null;
  selectedImage: ImageOut | null;
  cancelling: boolean;
  canUpscale: boolean;
  upscaling: boolean;
  onCancel: () => void;
  onReuse: (image: ImageOut) => void;
  onImg2Img: (image: ImageOut) => void;
  onUpscale: (image: ImageOut, options?: { refine?: boolean }) => void;
  onDelete: (image: ImageOut) => void;
  onOpenLightbox: (image: ImageOut) => void;
  onUseExample: () => void;
}

function useNow(enabled: boolean): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    if (!enabled) return;
    setNow(Date.now());
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [enabled]);
  return now;
}

function formatCfg(value: number): string {
  return value.toLocaleString('pt-BR', { maximumFractionDigits: 2 });
}

function elapsedSecondsSince(iso: string | null | undefined, now: number): number {
  if (!iso) return 0;
  const then = new Date(iso).getTime();
  if (Number.isNaN(then)) return 0;
  return Math.max(0, (now - then) / 1000);
}

interface ActiveViewProps {
  job: GenerationOut;
  cancelling: boolean;
  onCancel: () => void;
}

function ActiveView({ job, cancelling, onCancel }: ActiveViewProps) {
  const now = useNow(true);
  const isQueued = job.status === 'queued';
  // Nunca mostra 100% enquanto a geração ainda está em execução (só ao concluir e salvar).
  const percent = isQueued ? 0 : Math.min(99, Math.max(0, job.progress));
  const totalSteps = Math.max(job.total_steps, job.steps * job.count, 1);
  const totalImages = Math.max(job.count, 1);
  const currentImage = Math.min(totalImages, Math.max(1, job.current_image + 1));
  const stage = job.stage ?? (isQueued ? 'queued' : job.current_step === 0 ? 'preparing' : 'base');
  const stageTitle = job.stage_label ?? STAGE_LABELS[stage] ?? 'Gerando';
  const preparing = !isQueued && stage === 'preparing';
  const postProcessing =
    !isQueued && (stage === 'vae' || stage === 'upscale' || stage === 'saving');
  const elapsed = isQueued
    ? elapsedSecondsSince(job.created_at, now)
    : elapsedSecondsSince(job.started_at ?? job.created_at, now);
  const estimatedTotal = job.metrics?.estimated_seconds;

  const title = isQueued
    ? 'Aguardando na fila'
    : cancelling
      ? 'Cancelando geração…'
      : postProcessing
        ? `${stageTitle}…`
        : preparing
          ? 'Preparando a geração…'
          : 'Sua imagem está tomando forma';

  const outputLabel = `${job.output_width ?? job.width} × ${job.output_height ?? job.height}`;
  const description = isQueued
    ? `Posição ${job.queue_position ?? '—'} na fila. A geração começa assim que a GPU estiver livre.`
    : cancelling
      ? 'Interrompendo o ComfyUI e liberando a fila…'
      : postProcessing
        ? (STAGE_HINTS[stage] ?? 'Finalizando a imagem… aguarde alguns instantes.')
        : preparing
          ? 'Carregando o modelo e iniciando os primeiros passos. A primeira geração pode levar alguns segundos a mais.'
          : `${STAGE_HINTS[stage] ?? ''} ${job.count === 1 ? 'Saída' : `${job.count} imagens`} ${outputLabel} (${totalSteps} passos no total).`;

  const timeValue =
    !isQueued && estimatedTotal && estimatedTotal > 0
      ? `${formatClock(elapsed)} / ~${formatDuration(estimatedTotal)}`
      : formatClock(elapsed);

  const stats = isQueued
    ? [
        { label: 'Posição na fila', value: `${job.queue_position ?? '—'}º` },
        { label: 'Imagens', value: String(totalImages) },
        { label: 'Tempo de espera', value: formatClock(elapsed) },
      ]
    : [
        {
          label: 'Estágio',
          value:
            stage === 'base' || stage === 'hires'
              ? `${stageTitle} (${job.current_step}/${totalSteps})`
              : stageTitle,
        },
        { label: 'Imagem', value: `${currentImage} de ${totalImages}` },
        { label: 'Tempo / est.', value: timeValue },
      ];

  const progressLabel = isQueued
    ? 'Na fila'
    : preparing
      ? 'Iniciando…'
      : `${stageTitle} · ${formatPercent(percent)}`;
  const indeterminate = isQueued || percent <= 1;

  return (
    <div className={styles.progressStage}>
      <div className={styles.progressTop}>
        <span className={styles.liveChip}>
          <span className={styles.liveDot} aria-hidden="true" />
          {isQueued ? 'Na fila' : cancelling ? 'Cancelando' : stageTitle}
        </span>
        <span className={styles.progressMeta}>
          {job.output_width ?? job.width} × {job.output_height ?? job.height} ·{' '}
          {job.total_steps || job.steps} passos · CFG {formatCfg(job.cfg)}
        </span>
      </div>

      <div className={styles.progressCenter}>
        <div className={styles.orbWrap} data-status={job.status} aria-hidden="true">
          <span className={styles.orbRing} />
          <span className={styles.orbCore}>
            <SparklesIcon width={34} height={34} />
          </span>
        </div>
        <h3 className={styles.progressTitle}>{title}</h3>
        <p className={styles.progressDescription}>{description}</p>
      </div>

      <div className={styles.progressPanel}>
        <div className={styles.progressBarHeader}>
          <span>{stageTitle}</span>
          <strong>{progressLabel}</strong>
        </div>
        <div
          className={styles.progressTrack}
          role="progressbar"
          aria-label="Progresso da geração"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={Math.round(percent)}
          aria-valuetext={`${stageTitle}, ${percent.toLocaleString('pt-BR', { maximumFractionDigits: 1 })} por cento`}
        >
          <div
            className={`${styles.progressFill} ${indeterminate ? styles.progressFillIndeterminate : ''}`}
            style={indeterminate ? undefined : { width: `${percent}%` }}
          />
        </div>

        <dl className={styles.progressStats}>
          {stats.map((stat) => (
            <div key={stat.label} className={styles.progressStat}>
              <dt>{stat.label}</dt>
              <dd title={stat.value}>{stat.value}</dd>
            </div>
          ))}
        </dl>

        <div className={styles.progressPrompt}>
          <span className={styles.promptLabel}>Prompt</span>
          <p title={job.prompt}>{truncate(job.prompt, 260)}</p>
        </div>
      </div>

      <button type="button" className={styles.cancelButton} onClick={onCancel} disabled={cancelling}>
        <StopIcon width={15} height={15} aria-hidden="true" />
        {cancelling ? 'Cancelando…' : 'Cancelar geração'}
      </button>
      <p className={styles.cancelHint}>
        A barra só chega a 100% depois que a imagem é salva no disco e liberada na galeria.
      </p>
    </div>
  );
}

interface ImageViewProps {
  image: ImageOut;
  canUpscale: boolean;
  upscaling: boolean;
  onReuse: (image: ImageOut) => void;
  onImg2Img: (image: ImageOut) => void;
  onUpscale: (image: ImageOut, options?: { refine?: boolean }) => void;
  onDelete: (image: ImageOut) => void;
  onOpenLightbox: (image: ImageOut) => void;
}

function ImageView({
  image,
  canUpscale,
  upscaling,
  onReuse,
  onImg2Img,
  onUpscale,
  onDelete,
  onOpenLightbox,
}: ImageViewProps) {
  const [failedImageId, setFailedImageId] = useState<string | null>(null);
  const [retryToken, setRetryToken] = useState(0);
  const [compareOpen, setCompareOpen] = useState(false);
  const [compareSplit, setCompareSplit] = useState(50);
  const failed = failedImageId === image.id;
  const hasComparison = Boolean(image.source_image_url);

  const metaItems = imageMetaItems(image);

  return (
    <div className={styles.result}>
      <div className={styles.resultHeader}>
        <div className={styles.resultHeading}>
          <p className={styles.eyebrow}>Resultado</p>
          <h2 className={styles.resultTitle}>Sua criação</h2>
        </div>
        <div className={styles.resultActions}>
          <a
            className={styles.downloadButton}
            href={image.download_url}
            download
            title="Baixar a imagem na resolução original"
          >
            <DownloadIcon width={16} height={16} aria-hidden="true" />
            Baixar
          </a>
          <button
            type="button"
            className={styles.ghostButton}
            onClick={() => onUpscale(image, { refine: false })}
            disabled={!canUpscale || upscaling}
            title={
              canUpscale
                ? 'Aumentar para HD (2×) com upscaler neural + nitidez sutil (~10–20 s)'
                : 'Requer motor online, sem geração ativa e um upscaler instalado'
            }
          >
            <SparklesIcon width={15} height={15} aria-hidden="true" />
            {upscaling ? 'Enviando…' : 'Aprimorar HD (2×)'}
          </button>
          <button
            type="button"
            className={styles.ghostButton}
            onClick={() => onImg2Img(image)}
            title="Usar esta imagem como base (img2img) para refinar detalhes ou variar"
          >
            Refinar (img2img)
          </button>
          <button
            type="button"
            className={styles.ghostButton}
            onClick={() => onReuse(image)}
            title="Preencher o formulário com os parâmetros desta imagem"
          >
            <RotateCcwIcon width={15} height={15} aria-hidden="true" />
            Reutilizar
          </button>
          {hasComparison && (
            <button
              type="button"
              className={styles.ghostButton}
              aria-pressed={compareOpen}
              onClick={() => setCompareOpen((open) => !open)}
              title="Comparar antes e depois com a imagem original"
            >
              {compareOpen ? 'Ver resultado' : 'Antes / Depois'}
            </button>
          )}
          <button
            type="button"
            className={styles.iconButton}
            onClick={() => onOpenLightbox(image)}
            title="Ver em tela cheia"
            aria-label="Ver imagem em tela cheia"
          >
            <ExpandIcon width={17} height={17} />
          </button>
          <button
            type="button"
            className={`${styles.iconButton} ${styles.iconButtonDanger}`}
            onClick={() => onDelete(image)}
            title="Excluir imagem"
            aria-label="Excluir imagem"
          >
            <TrashIcon width={17} height={17} />
          </button>
        </div>
      </div>

      <div className={styles.stage}>
        {failed ? (
          <div className={styles.imageFallback} role="alert">
            <ImageIcon width={30} height={30} aria-hidden="true" />
            <p>Não foi possível carregar a imagem.</p>
            <button
              type="button"
              className={styles.retryButton}
              onClick={() => {
                setFailedImageId(null);
                setRetryToken((value) => value + 1);
              }}
            >
              Tentar novamente
            </button>
          </div>
        ) : compareOpen && image.source_image_url ? (
          <div className={styles.compareWrap}>
            <div className={styles.compareFrame}>
              <img
                className={styles.compareBase}
                src={image.url}
                alt="Depois (aprimorada)"
                draggable={false}
              />
              <img
                className={styles.compareBefore}
                src={image.source_image_url}
                alt="Antes (original)"
                draggable={false}
                style={{ clipPath: `inset(0 ${100 - compareSplit}% 0 0)` }}
              />
              <span
                className={styles.compareDivider}
                style={{ left: `${compareSplit}%` }}
                aria-hidden="true"
              />
              <span className={styles.compareBadgeLeft}>Antes</span>
              <span className={styles.compareBadgeRight}>Depois ({image.width}×{image.height})</span>
            </div>
            <label className={styles.compareSliderRow}>
              <span>Antes</span>
              <input
                type="range"
                min={0}
                max={100}
                value={compareSplit}
                onChange={(event) => setCompareSplit(Number(event.target.value))}
                aria-label="Comparar antes e depois"
              />
              <span>Depois</span>
            </label>
          </div>
        ) : (
          <button
            type="button"
            className={styles.stageButton}
            onClick={() => onOpenLightbox(image)}
            aria-label="Ampliar imagem em tela cheia"
          >
            <img
              key={`${image.id}-${retryToken}`}
              className={styles.stageImage}
              src={image.url}
              alt={`Imagem gerada: ${truncate(image.prompt, 180)}`}
              draggable={false}
              onError={() => setFailedImageId(image.id)}
            />
            <span className={styles.stageHint} aria-hidden="true">
              <ExpandIcon width={13} height={13} />
              Clique para ampliar
            </span>
            <span className={styles.stageSize} aria-hidden="true">
              {image.width} × {image.height}
            </span>
          </button>
        )}
      </div>

      <div className={styles.details}>
        <div className={styles.promptBlock}>
          <span className={styles.promptLabel}>Prompt</span>
          <p className={styles.promptText}>{image.prompt}</p>
          {image.negative_prompt && (
            <p className={styles.negativeText}>
              <span className={styles.negativeLabel}>Prompt negativo:</span> {image.negative_prompt}
            </p>
          )}
          {image.web_research?.summary && (
            <p className={styles.negativeText}>
              <span className={styles.negativeLabel}>Busca Tempest-AI:</span>{' '}
              {image.web_research.summary}
            </p>
          )}
        </div>

        <dl className={styles.metaGrid}>
          {metaItems.map((item) => (
            <div key={item.label} className={styles.metaItem}>
              <dt>{item.label}</dt>
              <dd title={item.title ?? item.value}>{item.value}</dd>
            </div>
          ))}
        </dl>
      </div>
    </div>
  );
}

function EmptyView({ onUseExample }: { onUseExample: () => void }) {
  return (
    <div className={styles.emptyState}>
      <div className={styles.emptyArt} aria-hidden="true">
        <span className={styles.emptyGlow} />
        <span className={styles.emptyIcon}>
          <SparklesIcon width={34} height={34} />
        </span>
      </div>
      <h2 className={styles.emptyTitle}>Sua próxima imagem começa com uma ideia</h2>
      <p className={styles.emptyText}>
        Descreva a cena ao lado e clique em <strong>Gerar imagem</strong>. Tudo é processado
        localmente, no seu próprio computador — nenhuma imagem ou prompt sai daqui.
      </p>
      <button type="button" className={styles.exampleButton} onClick={onUseExample}>
        <SparklesIcon width={16} height={16} aria-hidden="true" />
        Experimentar um exemplo
      </button>
      <ul className={styles.emptyPerks}>
        <li>100% local e offline</li>
        <li>Sem cadastro</li>
        <li>Sem custo por imagem</li>
      </ul>
    </div>
  );
}

export function Viewer({
  activeJob,
  selectedImage,
  cancelling,
  canUpscale,
  upscaling,
  onCancel,
  onReuse,
  onImg2Img,
  onUpscale,
  onDelete,
  onOpenLightbox,
  onUseExample,
}: ViewerProps) {
  return (
    <section className={styles.card} aria-label="Resultado da geração">
      {activeJob ? (
        <ActiveView job={activeJob} cancelling={cancelling} onCancel={onCancel} />
      ) : selectedImage ? (
        <ImageView
          key={selectedImage.id}
          image={selectedImage}
          canUpscale={canUpscale}
          upscaling={upscaling}
          onReuse={onReuse}
          onImg2Img={onImg2Img}
          onUpscale={onUpscale}
          onDelete={onDelete}
          onOpenLightbox={onOpenLightbox}
        />
      ) : (
        <>
          <div className={styles.resultHeader}>
            <div className={styles.resultHeading}>
              <p className={styles.eyebrow}>Resultado</p>
              <h2 className={styles.resultTitle}>Sua criação</h2>
            </div>
          </div>
          <EmptyView onUseExample={onUseExample} />
        </>
      )}
    </section>
  );
}
