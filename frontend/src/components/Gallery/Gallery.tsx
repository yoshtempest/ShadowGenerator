import { useState } from 'react';
import type { GenerationOut, ImageOut } from '../../types';
import { STAGE_LABELS, STATUS_LABELS } from '../../lib/constants';
import {
  formatCfgValue,
  formatDateTime,
  formatDuration,
  formatPercent,
  formatRelativeTime,
  isActiveStatus,
  samplerLabel,
  shortModelName,
  truncate,
} from '../../lib/format';
import {
  AlertTriangleIcon,
  CheckIcon,
  DownloadIcon,
  ExpandIcon,
  HistoryIcon,
  ImageIcon,
  RefreshCwIcon,
  RotateCcwIcon,
  StopIcon,
  TrashIcon,
} from '../Icons';
import styles from './Gallery.module.css';

export type LibraryTab = 'gallery' | 'history';

interface GalleryProps {
  images: ImageOut[];
  imagesTotal: number;
  imagesLoaded: boolean;
  imagesError: string | null;
  loadingMoreImages: boolean;
  onLoadMoreImages: () => void;
  onRetryImages: () => void;
  selectedImageId: string | null;
  onSelectImage: (image: ImageOut) => void;
  onOpenLightbox: (image: ImageOut) => void;
  onDeleteImage: (image: ImageOut) => void;

  generations: GenerationOut[];
  generationsTotal: number;
  generationsLoaded: boolean;
  generationsError: string | null;
  loadingMoreGenerations: boolean;
  onLoadMoreGenerations: () => void;
  onRetryGenerations: () => void;
  activeJobId: string | null;
  cancellingId: string | null;
  onCancelGeneration: (generation: GenerationOut) => void;
  onDeleteGeneration: (generation: GenerationOut) => void;
  onReuseGeneration: (image: ImageOut) => void;
  onCreateFirst: () => void;
}

function GallerySkeleton() {
  const heights = [210, 150, 240, 180, 200, 160];
  return (
    <div className={styles.skeletonGrid} aria-hidden="true">
      {heights.map((height, index) => (
        <div
          key={`${height}-${index}`}
          className={styles.skeletonTile}
          style={{ height }}
        />
      ))}
    </div>
  );
}

function HistorySkeleton() {
  return (
    <div className={styles.historyList} aria-hidden="true">
      {[0, 1, 2].map((item) => (
        <div key={item} className={styles.skeletonCard}>
          <span className={styles.skeletonLine} style={{ width: '32%' }} />
          <span className={styles.skeletonLine} style={{ width: '82%' }} />
          <span className={styles.skeletonLine} style={{ width: '58%' }} />
          <div className={styles.skeletonThumbs}>
            <span />
            <span />
          </div>
        </div>
      ))}
    </div>
  );
}

interface ErrorStateProps {
  title: string;
  message: string;
  onRetry: () => void;
}

function ErrorState({ title, message, onRetry }: ErrorStateProps) {
  return (
    <div className={styles.state} role="alert">
      <span className={`${styles.stateIcon} ${styles.stateIconError}`} aria-hidden="true">
        <AlertTriangleIcon width={26} height={26} />
      </span>
      <p className={styles.stateTitle}>{title}</p>
      <p className={styles.stateText}>{message}</p>
      <button type="button" className={styles.retryButton} onClick={onRetry}>
        <RefreshCwIcon width={15} height={15} aria-hidden="true" />
        Tentar novamente
      </button>
    </div>
  );
}

export function Gallery({
  images,
  imagesTotal,
  imagesLoaded,
  imagesError,
  loadingMoreImages,
  onLoadMoreImages,
  onRetryImages,
  selectedImageId,
  onSelectImage,
  onOpenLightbox,
  onDeleteImage,
  generations,
  generationsTotal,
  generationsLoaded,
  generationsError,
  loadingMoreGenerations,
  onLoadMoreGenerations,
  onRetryGenerations,
  activeJobId,
  cancellingId,
  onCancelGeneration,
  onDeleteGeneration,
  onReuseGeneration,
  onCreateFirst,
}: GalleryProps) {
  const [tab, setTab] = useState<LibraryTab>('gallery');
  const [brokenImages, setBrokenImages] = useState<Set<string>>(() => new Set());

  const markBroken = (id: string) => {
    setBrokenImages((previous) => {
      if (previous.has(id)) return previous;
      const next = new Set(previous);
      next.add(id);
      return next;
    });
  };

  const hasMoreImages = images.length < imagesTotal;
  const hasMoreGenerations = generations.length < generationsTotal;

  return (
    <section className={styles.card} aria-label="Biblioteca de imagens">
      <div className={styles.header}>
        <div className={styles.tabs} role="tablist" aria-label="Visualização da biblioteca">
          <button
            type="button"
            role="tab"
            id="tab-gallery"
            aria-selected={tab === 'gallery'}
            aria-controls="panel-gallery"
            className={styles.tab}
            onClick={() => setTab('gallery')}
          >
            <ImageIcon width={16} height={16} aria-hidden="true" />
            Galeria
            <span className={styles.tabCount}>{imagesTotal}</span>
          </button>
          <button
            type="button"
            role="tab"
            id="tab-history"
            aria-selected={tab === 'history'}
            aria-controls="panel-history"
            className={styles.tab}
            onClick={() => setTab('history')}
          >
            <HistoryIcon width={16} height={16} aria-hidden="true" />
            Histórico
            <span className={styles.tabCount}>{generationsTotal}</span>
          </button>
        </div>
        <p className={styles.headerHint}>
          {tab === 'gallery'
            ? 'Clique em uma imagem para vê-la no painel principal.'
            : 'Acompanhe gerações em andamento e repita ou exclua resultados.'}
        </p>
      </div>

      {tab === 'gallery' ? (
        <div
          id="panel-gallery"
          role="tabpanel"
          aria-labelledby="tab-gallery"
          className={styles.panel}
        >
          {!imagesLoaded && !imagesError && <GallerySkeleton />}

          {imagesError && (
            <ErrorState
              title="Não foi possível carregar a galeria"
              message={imagesError}
              onRetry={onRetryImages}
            />
          )}

          {imagesLoaded && !imagesError && images.length === 0 && (
            <div className={styles.state}>
              <span className={styles.stateIcon} aria-hidden="true">
                <ImageIcon width={28} height={28} />
              </span>
              <p className={styles.stateTitle}>Sua galeria está vazia</p>
              <p className={styles.stateText}>
                As imagens que você gerar aparecem aqui automaticamente, prontas para baixar,
                reutilizar ou excluir.
              </p>
              <button type="button" className={styles.primaryButton} onClick={onCreateFirst}>
                <ImageIcon width={16} height={16} aria-hidden="true" />
                Criar minha primeira imagem
              </button>
            </div>
          )}

          {imagesLoaded && !imagesError && images.length > 0 && (
            <>
              <div className={styles.masonry}>
                {images.map((image) => {
                  const selected = image.id === selectedImageId;
                  const broken = brokenImages.has(image.id);
                  return (
                    <figure
                      key={image.id}
                      className={styles.tile}
                      data-selected={selected}
                      data-broken={broken}
                    >
                      <button
                        type="button"
                        className={styles.tileMain}
                        onClick={() => onSelectImage(image)}
                        aria-pressed={selected}
                        aria-label={`Selecionar imagem: ${truncate(image.prompt, 90)}`}
                        title={truncate(image.prompt, 160)}
                      >
                        {broken ? (
                          <span className={styles.tileBroken}>
                            <ImageIcon width={24} height={24} aria-hidden="true" />
                            Prévia indisponível
                          </span>
                        ) : (
                          <img
                            className={styles.tileImage}
                            src={image.thumbnail_url}
                            alt={truncate(image.prompt, 160)}
                            width={image.width}
                            height={image.height}
                            loading="lazy"
                            decoding="async"
                            draggable={false}
                            style={{ aspectRatio: `${image.width} / ${image.height}` }}
                            onError={() => markBroken(image.id)}
                          />
                        )}
                      </button>

                      {selected && (
                        <span className={styles.selectedBadge} aria-hidden="true">
                          <CheckIcon width={12} height={12} />
                          <span className={styles.selectedLabel}>Selecionada</span>
                        </span>
                      )}

                      <div className={styles.tileActions}>
                        <button
                          type="button"
                          className={styles.tileAction}
                          onClick={() => onOpenLightbox(image)}
                          title="Ver em tela cheia"
                          aria-label={`Ver em tela cheia: ${truncate(image.prompt, 80)}`}
                        >
                          <ExpandIcon width={16} height={16} />
                        </button>
                        <a
                          className={styles.tileAction}
                          href={image.download_url}
                          download
                          title="Baixar imagem"
                          aria-label={`Baixar imagem: ${truncate(image.prompt, 80)}`}
                        >
                          <DownloadIcon width={16} height={16} />
                        </a>
                        <button
                          type="button"
                          className={`${styles.tileAction} ${styles.tileActionDanger}`}
                          onClick={() => onDeleteImage(image)}
                          title="Excluir imagem"
                          aria-label={`Excluir imagem: ${truncate(image.prompt, 80)}`}
                        >
                          <TrashIcon width={16} height={16} />
                        </button>
                      </div>

                      <figcaption className={styles.tileCaption}>
                        <span className={styles.tilePrompt}>{truncate(image.prompt, 140)}</span>
                        <span className={styles.tileMeta}>
                          {image.width} × {image.height} · seed {image.seed}
                        </span>
                      </figcaption>
                    </figure>
                  );
                })}
              </div>

              <div className={styles.footer}>
                <span className={styles.footerCount}>
                  Mostrando {images.length} de {imagesTotal}{' '}
                  {imagesTotal === 1 ? 'imagem' : 'imagens'}
                </span>
                {hasMoreImages && (
                  <button
                    type="button"
                    className={styles.moreButton}
                    onClick={onLoadMoreImages}
                    disabled={loadingMoreImages}
                  >
                    {loadingMoreImages ? (
                      <span className={styles.buttonSpinner} aria-hidden="true" />
                    ) : (
                      <ImageIcon width={15} height={15} aria-hidden="true" />
                    )}
                    {loadingMoreImages ? 'Carregando…' : 'Carregar mais imagens'}
                  </button>
                )}
              </div>
            </>
          )}
        </div>
      ) : (
        <div
          id="panel-history"
          role="tabpanel"
          aria-labelledby="tab-history"
          className={styles.panel}
        >
          {!generationsLoaded && !generationsError && <HistorySkeleton />}

          {generationsError && (
            <ErrorState
              title="Não foi possível carregar o histórico"
              message={generationsError}
              onRetry={onRetryGenerations}
            />
          )}

          {generationsLoaded && !generationsError && generations.length === 0 && (
            <div className={styles.state}>
              <span className={styles.stateIcon} aria-hidden="true">
                <HistoryIcon width={28} height={28} />
              </span>
              <p className={styles.stateTitle}>Nenhuma geração ainda</p>
              <p className={styles.stateText}>
                Cada geração fica registrada aqui com seus parâmetros, status e imagens.
              </p>
            </div>
          )}

          {generationsLoaded && !generationsError && generations.length > 0 && (
            <>
              <div className={styles.historyList}>
                {generations.map((generation) => {
                  const active = isActiveStatus(generation.status);
                  const isQueued = generation.status === 'queued';
                  const duration = generation.started_at
                    ? formatDuration(
                        Math.max(
                          0,
                          ((generation.completed_at
                            ? new Date(generation.completed_at).getTime()
                            : Date.now()) -
                            new Date(generation.started_at).getTime()) /
                            1000,
                        ),
                      )
                    : null;
                  const firstImage = generation.images[0] ?? null;
                  const isCancelling = cancellingId === generation.id;

                  return (
                    <article
                      key={generation.id}
                      className={styles.genCard}
                      data-status={generation.status}
                      aria-label={`Geração: ${truncate(generation.prompt, 70)}`}
                    >
                      <div className={styles.genTop}>
                        <span className={styles.statusBadge} data-status={generation.status}>
                          {active && <span className={styles.statusDot} aria-hidden="true" />}
                          {STATUS_LABELS[generation.status]}
                        </span>
                        <time
                          className={styles.genTime}
                          dateTime={generation.created_at}
                          title={formatDateTime(generation.created_at)}
                        >
                          {formatRelativeTime(generation.created_at)}
                        </time>
                        <div className={styles.genActions}>
                          {active && (
                            <button
                              type="button"
                              className={`${styles.genAction} ${styles.genActionDanger}`}
                              onClick={() => onCancelGeneration(generation)}
                              disabled={isCancelling}
                              title="Cancelar esta geração"
                            >
                              <StopIcon width={13} height={13} aria-hidden="true" />
                              {isCancelling ? 'Cancelando…' : 'Cancelar'}
                            </button>
                          )}
                          {generation.status === 'completed' && firstImage && (
                            <button
                              type="button"
                              className={styles.genAction}
                              onClick={() => onReuseGeneration(firstImage)}
                              title="Reutilizar os parâmetros desta geração"
                            >
                              <RotateCcwIcon width={14} height={14} aria-hidden="true" />
                              Reutilizar
                            </button>
                          )}
                          <button
                            type="button"
                            className={`${styles.genAction} ${styles.genActionDanger}`}
                            onClick={() => onDeleteGeneration(generation)}
                            disabled={active}
                            title={
                              active
                                ? 'Não é possível excluir uma geração em andamento. Cancele primeiro.'
                                : 'Excluir geração e suas imagens'
                            }
                            aria-label={`Excluir geração: ${truncate(generation.prompt, 70)}`}
                          >
                            <TrashIcon width={14} height={14} aria-hidden="true" />
                            Excluir
                          </button>
                        </div>
                      </div>

                      <p className={styles.genPrompt} title={generation.prompt}>
                        {truncate(generation.prompt, 300)}
                      </p>

                      <div className={styles.genChips}>
                        <span className={styles.chip}>
                          {generation.width} × {generation.height}
                        </span>
                        <span className={styles.chip}>
                          {generation.count} {generation.count === 1 ? 'imagem' : 'imagens'}
                        </span>
                        <span className={styles.chip}>seed {generation.seed}</span>
                        <span className={styles.chip}>{generation.steps} passos</span>
                        <span className={styles.chip}>CFG {formatCfgValue(generation.cfg)}</span>
                        <span className={styles.chip} title={generation.model}>
                          {shortModelName(generation.model)}
                        </span>
                        <span className={styles.chip}>
                          {samplerLabel(generation.sampler, generation.scheduler)}
                        </span>
                      </div>

                      {active && (
                        <div className={styles.genProgress}>
                          <div className={styles.genProgressHead}>
                            <span>
                              {isQueued
                                ? 'Aguardando na fila'
                                : (() => {
                                    const st = generation.stage ?? 'preparing';
                                    const lbl =
                                      generation.stage_label ?? STAGE_LABELS[st] ?? 'Gerando';
                                    if (st === 'base' || st === 'hires') {
                                      return `${lbl} · Etapa ${generation.current_step} de ${Math.max(generation.total_steps, generation.steps * generation.count)}`;
                                    }
                                    return `${lbl}…`;
                                  })()}
                            </span>
                            <strong>
                              {isQueued ? '—' : formatPercent(Math.min(99, generation.progress))}
                            </strong>
                          </div>
                          <div
                            className={styles.genProgressTrack}
                            role="progressbar"
                            aria-valuemin={0}
                            aria-valuemax={100}
                            aria-valuenow={Math.round(Math.min(99, generation.progress))}
                            aria-label="Progresso da geração"
                          >
                            <div
                              className={`${styles.genProgressFill} ${
                                isQueued || generation.progress <= 1
                                  ? styles.genProgressIndeterminate
                                  : ''
                              }`}
                              style={
                                isQueued || generation.progress <= 1
                                  ? undefined
                                  : {
                                      width: `${Math.min(99, Math.max(0, generation.progress))}%`,
                                    }
                              }
                            />
                          </div>
                          <span className={styles.genProgressHint}>
                            {isQueued
                              ? `Posição ${generation.queue_position ?? '—'} na fila`
                              : `Imagem ${Math.min(generation.count, generation.current_image + 1)} de ${generation.count}`}
                          </span>
                        </div>
                      )}

                      {generation.status === 'failed' && (
                        <div className={styles.genError} role="alert">
                          <AlertTriangleIcon width={15} height={15} aria-hidden="true" />
                          <span>{generation.error ?? 'A geração falhou sem detalhes.'}</span>
                        </div>
                      )}

                      {generation.status === 'cancelled' && (
                        <p className={styles.genNote}>
                          {generation.images.length > 0
                            ? `Geração cancelada. ${generation.images.length} ${generation.images.length === 1 ? 'imagem já concluída foi mantida' : 'imagens já concluídas foram mantidas'}.`
                            : 'Geração cancelada antes de concluir. Nenhuma imagem foi salva.'}
                        </p>
                      )}

                      {generation.images.length > 0 && (
                        <div className={styles.genThumbs}>
                          {generation.images.map((image) => (
                            <button
                              key={image.id}
                              type="button"
                              className={styles.genThumb}
                              onClick={() => onOpenLightbox(image)}
                              title="Abrir em tela cheia"
                              aria-label={`Abrir imagem: ${truncate(generation.prompt, 70)}`}
                            >
                              <img
                                src={image.thumbnail_url}
                                alt={truncate(generation.prompt, 120)}
                                loading="lazy"
                                decoding="async"
                                width={image.width}
                                height={image.height}
                              />
                            </button>
                          ))}
                        </div>
                      )}

                      {generation.status === 'completed' && (
                        <p className={styles.genFoot}>
                          {generation.images.length}{' '}
                          {generation.images.length === 1 ? 'imagem salva' : 'imagens salvas'}
                          {duration ? ` · concluída em ${duration}` : ''}
                          {activeJobId === generation.id ? ' · acompanhando agora' : ''}
                        </p>
                      )}
                    </article>
                  );
                })}
              </div>

              <div className={styles.footer}>
                <span className={styles.footerCount}>
                  Mostrando {generations.length} de {generationsTotal}{' '}
                  {generationsTotal === 1 ? 'geração' : 'gerações'}
                </span>
                {hasMoreGenerations && (
                  <button
                    type="button"
                    className={styles.moreButton}
                    onClick={onLoadMoreGenerations}
                    disabled={loadingMoreGenerations}
                  >
                    {loadingMoreGenerations ? (
                      <span className={styles.buttonSpinner} aria-hidden="true" />
                    ) : (
                      <HistoryIcon width={15} height={15} aria-hidden="true" />
                    )}
                    {loadingMoreGenerations ? 'Carregando…' : 'Carregar mais gerações'}
                  </button>
                )}
              </div>
            </>
          )}
        </div>
      )}
    </section>
  );
}
