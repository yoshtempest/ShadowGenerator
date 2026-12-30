import { useEffect, useState } from 'react';
import type { GenerationOut, ImageOut } from '../../types';
import {
  formatBytes,
  formatClock,
  formatDateTime,
  formatPercent,
  samplerLabel,
  shortModelName,
  truncate,
} from '../../lib/format';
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
  onCancel: () => void;
  onReuse: (image: ImageOut) => void;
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
  const percent = Math.min(100, Math.max(0, job.progress));
  const totalSteps = Math.max(job.total_steps, job.steps * job.count, 1);
  const totalImages = Math.max(job.count, 1);
  const currentImage = Math.min(totalImages, Math.max(1, job.current_image + 1));
  const preparing = !isQueued && job.current_step === 0;
  const elapsed = isQueued
    ? elapsedSecondsSince(job.created_at, now)
    : elapsedSecondsSince(job.started_at ?? job.created_at, now);

  const title = isQueued
    ? 'Aguardando na fila'
    : preparing
      ? 'Preparando a geração…'
      : 'Sua imagem está tomando forma';
  const description = isQueued
    ? `Posição ${job.queue_position ?? '—'} na fila. A geração começa assim que a GPU estiver livre.`
    : preparing
      ? 'Carregando o modelo e iniciando os primeiros passos. A primeira geração pode levar alguns segundos a mais.'
      : `${job.count === 1 ? 'Uma imagem' : `${job.count} imagens`} de ${job.width} × ${job.height}, com ${job.steps} passos cada.`;

  const stats = isQueued
    ? [
        { label: 'Posição na fila', value: `${job.queue_position ?? '—'}º` },
        { label: 'Imagens', value: String(totalImages) },
        { label: 'Tempo de espera', value: formatClock(elapsed) },
      ]
    : [
        { label: 'Etapa', value: `${job.current_step} de ${totalSteps}` },
        { label: 'Imagem', value: `${currentImage} de ${totalImages}` },
        { label: 'Tempo', value: formatClock(elapsed) },
      ];

  const progressLabel = isQueued ? 'Na fila' : preparing ? 'Iniciando…' : formatPercent(percent);
  const indeterminate = isQueued || percent <= 0;

  return (
    <div className={styles.progressStage}>
      <div className={styles.progressTop}>
        <span className={styles.liveChip}>
          <span className={styles.liveDot} aria-hidden="true" />
          {isQueued ? 'Na fila' : preparing ? 'Preparando' : 'Gerando agora'}
        </span>
        <span className={styles.progressMeta}>
          {job.width} × {job.height} · {job.steps} passos · CFG {formatCfg(job.cfg)}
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
          <span>Progresso</span>
          <strong>{progressLabel}</strong>
        </div>
        <div
          className={styles.progressTrack}
          role="progressbar"
          aria-label="Progresso da geração"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={Math.round(percent)}
          aria-valuetext={`${progressLabel}, ${percent.toLocaleString('pt-BR', { maximumFractionDigits: 1 })} por cento`}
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
              <dd>{stat.value}</dd>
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
        Você pode continuar ajustando o formulário enquanto a GPU trabalha.
      </p>
    </div>
  );
}

interface ImageViewProps {
  image: ImageOut;
  onReuse: (image: ImageOut) => void;
  onDelete: (image: ImageOut) => void;
  onOpenLightbox: (image: ImageOut) => void;
}

function ImageView({ image, onReuse, onDelete, onOpenLightbox }: ImageViewProps) {
  const [failedImageId, setFailedImageId] = useState<string | null>(null);
  const [retryToken, setRetryToken] = useState(0);
  const failed = failedImageId === image.id;

  const metaItems: Array<{ label: string; value: string; title?: string }> = [
    {
      label: 'Modelo',
      value: shortModelName(image.model),
      title: image.model,
    },
    { label: 'Resolução', value: `${image.width} × ${image.height}` },
    { label: 'Seed', value: `#${image.seed}` },
    { label: 'Passos', value: String(image.steps) },
    { label: 'CFG', value: formatCfg(image.cfg) },
    {
      label: 'Amostrador',
      value: samplerLabel(image.sampler, image.scheduler),
    },
    { label: 'Criada em', value: formatDateTime(image.created_at) },
    { label: 'Arquivo', value: formatBytes(image.file_size) },
  ];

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
            onClick={() => onReuse(image)}
            title="Preencher o formulário com os parâmetros desta imagem"
          >
            <RotateCcwIcon width={15} height={15} aria-hidden="true" />
            Reutilizar
          </button>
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
  onCancel,
  onReuse,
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
          onReuse={onReuse}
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
