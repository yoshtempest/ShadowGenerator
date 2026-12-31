import type { EngineStatus, QueueStats, SocketStatus } from '../../types';
import { formatVram, shortDeviceName } from '../../lib/format';
import { RefreshCwIcon, SparklesIcon } from '../Icons';
import styles from './Header.module.css';

interface HeaderProps {
  engine: EngineStatus | null;
  socketStatus: SocketStatus;
  queue: QueueStats;
  checking: boolean;
  onRefresh: () => void;
}

type Tone = 'online' | 'busy' | 'danger' | 'pending';

interface StatusView {
  tone: Tone;
  label: string;
  detail: string;
  title: string;
}

function describeStatus(
  engine: EngineStatus | null,
  socketStatus: SocketStatus,
  queue: QueueStats,
  checking: boolean,
): StatusView {
  if (socketStatus === 'offline') {
    return {
      tone: 'danger',
      label: 'Servidor offline',
      detail: 'Backend desconectado · reconectando',
      title:
        'Sem conexão WebSocket com o backend local do ShadowGenerator. Verifique se o servidor FastAPI está em execução.',
    };
  }

  if (!engine) {
    return {
      tone: checking ? 'pending' : 'danger',
      label: checking ? 'Verificando motor' : 'Status indisponível',
      detail: checking ? 'Conectando ao ComfyUI' : 'Clique para tentar novamente',
      title: 'Verificando a conexão com o motor de geração.',
    };
  }

  const device = shortDeviceName(engine.device_name);
  const vram = engine.vram_total_mb ? `${formatVram(engine.vram_total_mb)} de VRAM` : null;
  const details = [engine.url, engine.version ? `ComfyUI ${engine.version}` : null, device, vram]
    .filter(Boolean)
    .join(' · ');

  if (engine.online) {
    if (engine.busy || queue.running > 0) {
      return {
        tone: 'busy',
        label: 'Motor ocupado',
        detail: device ? `Gerando · ${device}` : 'Gerando imagem…',
        title: `ComfyUI ocupado gerando imagem (${details}). Clique para atualizar o status.`,
      };
    }
    const detailParts = [device, engine.vram_total_mb ? formatVram(engine.vram_total_mb) : null].filter(
      Boolean,
    );
    return {
      tone: 'online',
      label: 'Motor online',
      detail: detailParts.length > 0 ? detailParts.join(' · ') : 'ComfyUI conectado',
      title: `Conectado: ${details}. Clique para verificar novamente.`,
    };
  }

  return {
    tone: 'danger',
    label: 'ComfyUI offline',
    detail: 'Motor não responde',
    title: `${engine.error ?? 'ComfyUI não respondeu.'} Endereço: ${engine.url}. Clique para verificar novamente.`,
  };
}

export function Header({ engine, socketStatus, queue, checking, onRefresh }: HeaderProps) {
  const view = describeStatus(engine, socketStatus, queue, checking);
  const spinning = checking || socketStatus === 'connecting';

  return (
    <header className={styles.header}>
      <div className={styles.inner}>
        <div className={styles.brand}>
          <span className={styles.logo} aria-hidden="true">
            <SparklesIcon width={22} height={22} />
          </span>
          <div className={styles.brandText}>
            <span className={styles.name}>ShadowGenerator</span>
            <span className={styles.tagline}>Estúdio local de imagens</span>
          </div>
        </div>

        <div className={styles.actions}>
          {queue.queued > 0 && (
            <span className={styles.queueChip} title="Gerações aguardando na fila">
              {queue.queued === 1 ? '1 na fila' : `${queue.queued} na fila`}
            </span>
          )}
          <button
            type="button"
            className={styles.statusButton}
            data-tone={view.tone}
            onClick={onRefresh}
            disabled={checking}
            title={view.title}
            aria-live="polite"
          >
            <span className={styles.dot} aria-hidden="true" />
            <span className={styles.statusText}>
              <span className={styles.statusLabel}>{view.label}</span>
              <span className={styles.statusDetail}>{view.detail}</span>
            </span>
            <RefreshCwIcon
              width={16}
              height={16}
              className={spinning ? styles.spinning : styles.refreshIcon}
            />
          </button>
        </div>
      </div>
    </header>
  );
}
