import type { ToastMessage } from '../../types';
import { AlertTriangleIcon, CheckIcon, InfoIcon, XIcon } from '../Icons';
import styles from './Toasts.module.css';

interface ToastsProps {
  toasts: ToastMessage[];
  onDismiss: (id: number) => void;
}

const ICONS = {
  success: CheckIcon,
  error: AlertTriangleIcon,
  info: InfoIcon,
} as const;

export function Toasts({ toasts, onDismiss }: ToastsProps) {
  if (toasts.length === 0) return null;

  return (
    <div className={styles.region} aria-live="polite" aria-relevant="additions">
      {toasts.map((toast) => {
        const Icon = ICONS[toast.kind];
        return (
          <div
            key={toast.id}
            className={styles.toast}
            data-kind={toast.kind}
            role={toast.kind === 'error' ? 'alert' : 'status'}
          >
            <span className={styles.icon} aria-hidden="true">
              <Icon width={17} height={17} />
            </span>
            <div className={styles.content}>
              <p className={styles.title}>{toast.title}</p>
              {toast.message && <p className={styles.message}>{toast.message}</p>}
            </div>
            <button
              type="button"
              className={styles.close}
              onClick={() => onDismiss(toast.id)}
              aria-label="Fechar notificação"
              title="Fechar"
            >
              <XIcon width={15} height={15} />
            </button>
            <span className={styles.timer} aria-hidden="true" />
          </div>
        );
      })}
    </div>
  );
}
