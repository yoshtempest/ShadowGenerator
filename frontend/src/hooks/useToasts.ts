import { useCallback, useRef, useState } from 'react';
import type { ToastMessage } from '../types';

const MAX_VISIBLE = 4;

export interface ToastApi {
  toasts: ToastMessage[];
  notify: (kind: ToastMessage['kind'], title: string, message?: string) => void;
  dismiss: (id: number) => void;
}

export function useToasts(): ToastApi {
  const [toasts, setToasts] = useState<ToastMessage[]>([]);
  const nextIdRef = useRef(1);

  const dismiss = useCallback((id: number) => {
    setToasts((previous) => previous.filter((toast) => toast.id !== id));
  }, []);

  const notify = useCallback(
    (kind: ToastMessage['kind'], title: string, message?: string) => {
      const id = nextIdRef.current;
      nextIdRef.current += 1;
      setToasts((previous) => [...previous.slice(-(MAX_VISIBLE - 1)), { id, kind, title, message }]);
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
