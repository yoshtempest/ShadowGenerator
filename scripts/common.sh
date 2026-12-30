#!/usr/bin/env bash
# Utilidades compartilhadas pelos scripts do ShadowGenerator.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"

BACKEND_DIR="$ROOT_DIR/backend"
FRONTEND_DIR="$ROOT_DIR/frontend"
ENGINE_DIR="$ROOT_DIR/engine"
COMFYUI_DIR="$ENGINE_DIR/ComfyUI"
ENGINE_VENV="$ENGINE_DIR/venv"
RUN_DIR="$ROOT_DIR/.run"

log() {
  printf '[ShadowGenerator] %s\n' "$*"
}

warn() {
  printf '[ShadowGenerator] AVISO: %s\n' "$*" >&2
}

fail() {
  printf '[ShadowGenerator] ERRO: %s\n' "$*" >&2
  exit 1
}

require_command() {
  local cmd="$1"
  local hint="${2:-}"
  if ! command -v "$cmd" >/dev/null 2>&1; then
    if [[ -n "$hint" ]]; then
      fail "Comando '$cmd' não encontrado. $hint"
    fi
    fail "Comando '$cmd' não encontrado."
  fi
}

is_http_up() {
  local url="$1"
  curl -fsS -m 2 "$url" >/dev/null 2>&1
}

# Inicia um processo em segundo plano, desacoplado do terminal, e grava o PID.
start_detached() {
  local pid_file="$1"
  local log_file="$2"
  shift 2

  mkdir -p "$(dirname "$pid_file")" "$(dirname "$log_file")"
  if command -v setsid >/dev/null 2>&1; then
    setsid "$@" >"$log_file" 2>&1 </dev/null &
  else
    nohup "$@" >"$log_file" 2>&1 </dev/null &
  fi
  echo $! >"$pid_file"
}

pid_is_running() {
  local pid_file="$1"
  [[ -f "$pid_file" ]] || return 1
  local pid
  pid="$(cat "$pid_file" 2>/dev/null || true)"
  [[ "$pid" =~ ^[0-9]+$ ]] || return 1
  kill -0 "$pid" 2>/dev/null
}

wait_for_http() {
  local url="$1"
  local timeout_seconds="$2"
  local label="$3"
  local elapsed=0

  while ((elapsed < timeout_seconds)); do
    if is_http_up "$url"; then
      return 0
    fi
    sleep 1
    elapsed=$((elapsed + 1))
  done
  warn "Tempo esgotado aguardando $label em $url."
  return 1
}

PYTHON_BIN="${PYTHON_BIN:-python3}"
