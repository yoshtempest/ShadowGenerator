#!/usr/bin/env bash
# Encerra backend e ComfyUI (incluindo processos filhos) iniciados por ./scripts/start.sh.

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"

stop_pid_file() {
  local label="$1"
  local pid_file="$2"
  if [[ ! -f "$pid_file" ]]; then
    log "$label: nenhum PID registrado."
    return 0
  fi
  local pid
  pid="$(cat "$pid_file" 2>/dev/null || true)"
  if [[ ! "$pid" =~ ^[0-9]+$ ]] || ! kill -0 "$pid" 2>/dev/null; then
    log "$label: processo não está mais em execução."
    rm -f "$pid_file"
    return 0
  fi
  log "Encerrando $label (PID $pid)..."
  stop_process_tree "$pid" "$label" 10
  rm -f "$pid_file"
}

stop_pid_file "Backend" "$RUN_DIR/backend.pid"
stop_pid_file "ComfyUI" "$RUN_DIR/comfyui.pid"
log "Finalizado."
