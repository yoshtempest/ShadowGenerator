import { useEffect, useRef, useState } from 'react';
import type { SocketStatus, StudioEvent } from '../types';

interface UseSocketOptions {
  onEvent: (event: StudioEvent) => void;
  onOpen?: () => void;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === 'object' && value !== null;
}

/**
 * Conexão WebSocket com reconexão exponencial (1 s até 15 s).
 * Callbacks são guardados em refs para que o efeito rode apenas uma vez.
 */
export function useSocket({ onEvent, onOpen }: UseSocketOptions): SocketStatus {
  const [status, setStatus] = useState<SocketStatus>('connecting');
  const onEventRef = useRef(onEvent);
  const onOpenRef = useRef(onOpen);

  useEffect(() => {
    onEventRef.current = onEvent;
    onOpenRef.current = onOpen;
  });

  useEffect(() => {
    let disposed = false;
    let socket: WebSocket | null = null;
    let retryTimer: number | undefined;
    let attempt = 0;

    const scheduleReconnect = () => {
      if (disposed) return;
      const delay = Math.min(15000, 1000 * 2 ** Math.min(attempt, 4));
      attempt += 1;
      retryTimer = window.setTimeout(connect, delay);
    };

    const connect = () => {
      if (disposed) return;
      const protocol = window.location.protocol === 'https:' ? 'wss:' : 'ws:';
      const url = `${protocol}//${window.location.host}/ws`;
      setStatus(attempt === 0 ? 'connecting' : 'offline');

      try {
        socket = new WebSocket(url);
      } catch {
        setStatus('offline');
        scheduleReconnect();
        return;
      }

      socket.onopen = () => {
        if (disposed) {
          socket?.close();
          return;
        }
        attempt = 0;
        setStatus('online');
        onOpenRef.current?.();
      };

      socket.onmessage = (message) => {
        if (typeof message.data !== 'string') return;
        try {
          const parsed: unknown = JSON.parse(message.data);
          if (!isRecord(parsed) || typeof parsed.type !== 'string' || !isRecord(parsed.data)) {
            return;
          }
          onEventRef.current(parsed as unknown as StudioEvent);
        } catch {
          // Mensagem malformada: ignora sem derrubar a conexão.
        }
      };

      socket.onerror = () => {
        // O navegador dispara onclose em seguida; a reconexão é agendada lá.
      };

      socket.onclose = () => {
        if (disposed) return;
        setStatus('offline');
        scheduleReconnect();
      };
    };

    connect();

    return () => {
      disposed = true;
      if (retryTimer !== undefined) window.clearTimeout(retryTimer);
      if (socket) {
        socket.onopen = null;
        socket.onmessage = null;
        socket.onerror = null;
        socket.onclose = null;
        if (
          socket.readyState === WebSocket.OPEN ||
          socket.readyState === WebSocket.CONNECTING
        ) {
          socket.close();
        }
      }
    };
  }, []);

  return status;
}
