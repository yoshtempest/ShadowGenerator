import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { createPortal } from 'react-dom';
import type { ImageOut } from '../../types';
import { lockBodyScroll } from '../../lib/scrollLock';
import { truncate } from '../../lib/format';
import { imageMetaItems } from '../../lib/metadata';
import {
  ChevronLeftIcon,
  ChevronRightIcon,
  DownloadIcon,
  ImageIcon,
  RotateCcwIcon,
  SparklesIcon,
  TrashIcon,
  XIcon,
} from '../Icons';
import styles from './Lightbox.module.css';

interface LightboxProps {
  image: ImageOut | null;
  images: ImageOut[];
  canUpscale: boolean;
  upscaling: boolean;
  onClose: () => void;
  onNavigate: (image: ImageOut) => void;
  onReuse: (image: ImageOut) => void;
  onImg2Img: (image: ImageOut) => void;
  onUpscale: (image: ImageOut, options?: { refine?: boolean }) => void;
  onDelete: (image: ImageOut) => void;
}

interface LightboxContentProps extends Omit<LightboxProps, 'image'> {
  image: ImageOut;
}

function LightboxContent({
  image,
  images,
  canUpscale,
  upscaling,
  onClose,
  onNavigate,
  onReuse,
  onImg2Img,
  onUpscale,
  onDelete,
}: LightboxContentProps) {
  const closeRef = useRef<HTMLButtonElement>(null);
  const [failed, setFailed] = useState(false);
  const [loaded, setLoaded] = useState(false);

  const list = useMemo(() => {
    const exists = images.some((item) => item.id === image.id);
    return exists ? images : [image, ...images];
  }, [images, image]);
  const index = Math.max(
    0,
    list.findIndex((item) => item.id === image.id),
  );
  const hasMultiple = list.length > 1;

  const goPrev = useCallback(() => {
    if (!hasMultiple) return;
    const previous = list[(index - 1 + list.length) % list.length];
    if (previous) onNavigate(previous);
  }, [hasMultiple, index, list, onNavigate]);

  const goNext = useCallback(() => {
    if (!hasMultiple) return;
    const next = list[(index + 1) % list.length];
    if (next) onNavigate(next);
  }, [hasMultiple, index, list, onNavigate]);

  useEffect(() => {
    setFailed(false);
    setLoaded(false);
  }, [image.id]);

  useEffect(() => {
    const previouslyFocused = document.activeElement as HTMLElement | null;
    const releaseScroll = lockBodyScroll();
    closeRef.current?.focus();

    return () => {
      releaseScroll();
      previouslyFocused?.focus?.();
    };
  }, []);

  useEffect(() => {
    const handleKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        event.preventDefault();
        onClose();
      } else if (event.key === 'ArrowLeft') {
        event.preventDefault();
        goPrev();
      } else if (event.key === 'ArrowRight') {
        event.preventDefault();
        goNext();
      } else if (event.key === 'Tab') {
        const root = closeRef.current?.closest('[role="dialog"]');
        if (!root) return;
        const focusable = Array.from(
          root.querySelectorAll<HTMLElement>(
            'button:not([disabled]), a[href], [tabindex]:not([tabindex="-1"])',
          ),
        ).filter((element) => element.offsetParent !== null || element === document.activeElement);
        if (focusable.length === 0) return;
        const first = focusable[0];
        const last = focusable[focusable.length - 1];
        if (event.shiftKey && document.activeElement === first) {
          event.preventDefault();
          last?.focus();
        } else if (!event.shiftKey && document.activeElement === last) {
          event.preventDefault();
          first?.focus();
        }
      }
    };
    window.addEventListener('keydown', handleKeyDown);
    return () => window.removeEventListener('keydown', handleKeyDown);
  }, [goNext, goPrev, onClose]);

  const meta = imageMetaItems(image);

  return (
    <div
      className={styles.backdrop}
      role="presentation"
      onMouseDown={(event) => {
        if (event.target === event.currentTarget) onClose();
      }}
    >
      <div
        className={styles.dialog}
        role="dialog"
        aria-modal="true"
        aria-label={`Imagem em tela cheia: ${truncate(image.prompt, 100)}`}
      >
        <div className={styles.stage}>
          <button
            ref={closeRef}
            type="button"
            className={styles.closeButton}
            onClick={onClose}
            aria-label="Fechar visualização"
            title="Fechar (Esc)"
          >
            <XIcon width={20} height={20} />
          </button>

          {hasMultiple && (
            <>
              <button
                type="button"
                className={`${styles.navButton} ${styles.navPrev}`}
                onClick={goPrev}
                aria-label="Imagem anterior"
                title="Anterior (←)"
              >
                <ChevronLeftIcon width={24} height={24} />
              </button>
              <button
                type="button"
                className={`${styles.navButton} ${styles.navNext}`}
                onClick={goNext}
                aria-label="Próxima imagem"
                title="Próxima (→)"
              >
                <ChevronRightIcon width={24} height={24} />
              </button>
            </>
          )}

          {failed ? (
            <div className={styles.imageError} role="alert">
              <ImageIcon width={34} height={34} aria-hidden="true" />
              <p>Não foi possível carregar a imagem.</p>
            </div>
          ) : (
            <>
              {!loaded && (
                <span className={styles.loading} role="status">
                  Carregando imagem…
                </span>
              )}
              <img
                key={image.id}
                className={styles.image}
                data-loaded={loaded}
                src={image.url}
                alt={truncate(image.prompt, 240)}
                draggable={false}
                onLoad={() => setLoaded(true)}
                onError={() => setFailed(true)}
              />
            </>
          )}

          <span className={styles.counter} aria-live="polite">
            {index + 1} / {list.length}
          </span>
        </div>

        <aside className={styles.sidebar}>
          <div className={styles.sidebarHeader}>
            <div>
              <p className={styles.eyebrow}>Detalhes</p>
              <h2 className={styles.title}>Imagem gerada</h2>
            </div>
          </div>

          <div className={styles.promptBlock}>
            <span className={styles.blockLabel}>Prompt</span>
            <p className={styles.promptText}>{image.prompt}</p>
            {image.negative_prompt && (
              <p className={styles.negativeText}>
                <span className={styles.negativeLabel}>Prompt negativo:</span>{' '}
                {image.negative_prompt}
              </p>
            )}
          </div>

          <dl className={styles.metaGrid}>
            {meta.map((item) => (
              <div key={item.label} className={styles.metaItem}>
                <dt>{item.label}</dt>
                <dd title={item.title ?? item.value}>{item.value}</dd>
              </div>
            ))}
          </dl>

          <div className={styles.actions}>
            <a className={styles.downloadButton} href={image.download_url} download>
              <DownloadIcon width={16} height={16} aria-hidden="true" />
              Baixar imagem
            </a>
            <button
              type="button"
              className={styles.secondaryButton}
              disabled={!canUpscale || upscaling}
              onClick={() => {
                onClose();
                onUpscale(image, { refine: false });
              }}
            >
              <SparklesIcon width={15} height={15} aria-hidden="true" />
              Aprimorar HD (2×)
            </button>
            <button
              type="button"
              className={styles.secondaryButton}
              onClick={() => onImg2Img(image)}
            >
              Refinar (img2img)
            </button>
            <button
              type="button"
              className={styles.secondaryButton}
              onClick={() => onReuse(image)}
            >
              <RotateCcwIcon width={15} height={15} aria-hidden="true" />
              Reutilizar parâmetros
            </button>
            <button
              type="button"
              className={`${styles.secondaryButton} ${styles.deleteButton}`}
              onClick={() => onDelete(image)}
            >
              <TrashIcon width={15} height={15} aria-hidden="true" />
              Excluir imagem
            </button>
          </div>

          <p className={styles.hint}>
            Use <kbd>←</kbd> e <kbd>→</kbd> para navegar e <kbd>Esc</kbd> para fechar.
          </p>
        </aside>
      </div>
    </div>
  );
}

export function Lightbox(props: LightboxProps) {
  if (!props.image) return null;
  return createPortal(
    <LightboxContent {...props} image={props.image} />,
    document.body,
  );
}
