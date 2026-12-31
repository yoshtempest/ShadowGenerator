import { useCallback, useRef, useState } from 'react';
import type { ToastMessage } from '../types';

const MAX_VISIBLE = 4;
const DEDUPE_COOLDOWN_MS = 12_000;

export interface ToastApi {
  toasts: ToastMessage[];
  notify: (kind: ToastMessage['kind'], title: string, message?: string) => void;
  dismiss: (id: number) => void;
}

export function useToasts(): ToastApi {
  const [toasts, setToasts] = useState<ToastMessage[]>([]);
  const nextIdRef = useRef(1);
  const lastShownRef = useRef<Map<string, number>>(new Map());

  const dismiss = useCallback((id: number) => {
    setToasts((previous) => previous.filter((toast) => toast.id !== id));
  }, []);

  const notify = useCallback(
    (kind: ToastMessage['kind'], title: string, message?: string) => {
      const key = `${kind}:${title}`;
      const now = Date.now();
      const previousTs = lastShownRef.current.get(key);
      if (previousTs !== undefined && now - previousTs < DEDUPE_COOLDOWN_MS) {
        return;
      }
      lastShownRef.current.set(key, now);
      if (lastShownRef.current.size > 50) {
        const oldestKey = lastShownRef.current.keys().next().value;
        if (oldestKey) lastShownRef.current.delete(oldestKey);
      }

      const id = nextIdRef.current;
      nextIdRef.current += 1;
      setToasts((previous) => [
        ...previous.filter((toast) => `${toast.kind}:${toast.title}` !== key).slice(-(MAX_VISIBLE - 1)),
        { id, kind, title, message },
      ]);
      window.setTimeout(
        () => {
          setToasts((previous) => previous.filter((toast) => toast.id !== id));
        },
        kind === 'error' ? 8000 : 5000,
      );
    },
    [],
  );

  return { toasts, notify, dismiss };
}
