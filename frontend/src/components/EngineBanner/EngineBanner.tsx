import type { EngineStatus, SocketStatus } from '../../types';
import { AlertTriangleIcon, RefreshCwIcon, ServerOffIcon } from '../Icons';
import styles from './EngineBanner.module.css';

interface EngineBannerProps {
  engine: EngineStatus | null;
  socketStatus: SocketStatus;
  healthError: string | null;
  checking: boolean;
  onRetry: () => void;
}

export function EngineBanner({
  engine,
  socketStatus,
  healthError,
  checking,
  onRetry,
}: EngineBannerProps) {
  const backendDown = socketStatus === 'offline';
  const engineDown = !backendDown && engine !== null && !engine.online;
  const healthFailed = !backendDown && !engineDown && (healthError !== null || !engine);

  if (!backendDown && !engineDown && !healthFailed) return null;

  let tone: 'danger' | 'warning' = 'danger';
  let title = 'Sem conexão com o servidor local (backend)';
  let message =
    healthError ??
    'O WebSocket do backend do ShadowGenerator desconectou. Tentando reconectar automaticamente.';
  let Icon = ServerOffIcon;
  let command: string | null = './scripts/start.sh';

  if (engineDown && engine) {
    tone = 'warning';
    Icon = AlertTriangleIcon;
    title = 'O motor de geração (ComfyUI) está offline';
    message =
      engine.error ??
      `Não foi possível conectar ao ComfyUI em ${engine.url}. Verifique se o processo está em execução.`;
    command = './scripts/start_engine.sh';
  } else if (healthFailed) {
    title = 'Não foi possível verificar o motor';
    message = healthError ?? 'A verificação de saúde do backend não retornou resposta.';
    command = null;
  }

  return (
    <div className={styles.wrapper}>
      <div className={styles.banner} data-tone={tone} role="status">
        <span className={styles.icon} aria-hidden="true">
          <Icon width={20} height={20} />
        </span>
        <div className={styles.content}>
          <p className={styles.title}>{title}</p>
          <p className={styles.message}>{message}</p>
          {command && (
            <p className={styles.hint}>
              Em um terminal, execute <code>{command}</code>
            </p>
          )}
        </div>
        <button type="button" className={styles.retry} onClick={onRetry} disabled={checking}>
          <RefreshCwIcon
            width={15}
            height={15}
            className={checking ? styles.spinning : undefined}
          />
          {checking ? 'Verificando…' : 'Verificar novamente'}
        </button>
      </div>
    </div>
  );
}
