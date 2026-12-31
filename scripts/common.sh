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
  curl -fsS -m 4 "$url" >/dev/null 2>&1
}

# Inicia um processo em segundo plano, em seu próprio grupo (setsid), e grava o PID.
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

# Encerra processo e filhos (grupo de processos quando iniciado com setsid).
stop_process_tree() {
  local pid="$1"
  local label="${2:-processo}"
  local timeout="${3:-10}"

  [[ "$pid" =~ ^[0-9]+$ ]] || return 0
  if ! kill -0 "$pid" 2>/dev/null; then
    return 0
  fi

  local pgid=""
  pgid="$(ps -o pgid= -p "$pid" 2>/dev/null | tr -d ' ' || true)"

  kill -TERM "$pid" 2>/dev/null || true
  if [[ -n "$pgid" && "$pgid" == "$pid" ]]; then
    kill -TERM -- "-$pgid" 2>/dev/null || true
  fi
  if command -v pkill >/dev/null 2>&1; then
    pkill -TERM -P "$pid" 2>/dev/null || true
  fi

  local waited=0
  while kill -0 "$pid" 2>/dev/null && ((waited < timeout)); do
    sleep 1
    waited=$((waited + 1))
  done

  if kill -0 "$pid" 2>/dev/null; then
    warn "$label (PID $pid) não encerrou em ${timeout}s; enviando SIGKILL."
    kill -KILL "$pid" 2>/dev/null || true
    if [[ -n "$pgid" && "$pgid" == "$pid" ]]; then
      kill -KILL -- "-$pgid" 2>/dev/null || true
    fi
    if command -v pkill >/dev/null 2>&1; then
      pkill -KILL -P "$pid" 2>/dev/null || true
    fi
  fi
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

detect_ram_total_mb() {
  if [[ -r /proc/meminfo ]]; then
    awk '/^MemTotal:/ { printf "%d\n", int($2 / 1024); exit }' /proc/meminfo 2>/dev/null || true
  fi
}

detect_vram_total_mb() {
  if command -v nvidia-smi >/dev/null 2>&1; then
    nvidia-smi --query-gpu=memory.total --format=csv,noheader,nounits 2>/dev/null \
      | head -n 1 | tr -dc '0-9' || true
  fi
}

# Resolve o perfil de memória ativo: 'low' (6 GB VRAM / 8 GB RAM) ou 'balanced'.
resolve_memory_profile() {
  if [[ "${SHADOW_LOW_MEMORY:-}" == "1" || "${SHADOW_LOW_MEMORY:-}" == "true" ]]; then
    echo "low"
    return 0
  fi
  case "${SHADOW_MEMORY_PROFILE:-auto}" in
    low)
      echo "low"
      return 0
      ;;
    balanced|high|normal)
      echo "balanced"
      return 0
      ;;
  esac
  local ram_mb vram_mb
  ram_mb="$(detect_ram_total_mb)"
  vram_mb="$(detect_vram_total_mb)"
  if [[ -n "$ram_mb" && "$ram_mb" -lt 12288 ]]; then
    echo "low"
    return 0
  fi
  if [[ -n "$vram_mb" && "$vram_mb" -le 6500 ]]; then
    echo "low"
    return 0
  fi
  echo "balanced"
}

# Preenche o array global COMFYUI_ARGS com flags seguras para o perfil ativo.
# NUNCA usa --force-fp16 nem --fp16-vae (causam imagens pretas na GTX 1660).
build_comfyui_args() {
  local host="$1"
  local port="$2"
  local profile="$3"

  COMFYUI_ARGS=(--listen "$host" --port "$port")

  if [[ "$profile" == "low" ]]; then
    local reserve_vram="${SHADOW_COMFYUI_RESERVE_VRAM:-0.5}"
    if [[ -n "$reserve_vram" && "$reserve_vram" != "0" ]]; then
      COMFYUI_ARGS+=(--reserve-vram "$reserve_vram")
    fi
    # Em hosts com 8 GB de RAM, evitar pinned memory (~3 GB travados fora do swap).
    if [[ "${SHADOW_COMFYUI_DISABLE_PINNED_MEMORY:-1}" != "0" ]]; then
      COMFYUI_ARGS+=(--disable-pinned-memory)
    fi
  elif [[ -n "${SHADOW_COMFYUI_RESERVE_VRAM:-}" && "${SHADOW_COMFYUI_RESERVE_VRAM}" != "0" ]]; then
    COMFYUI_ARGS+=(--reserve-vram "$SHADOW_COMFYUI_RESERVE_VRAM")
  fi

  if [[ "${SHADOW_COMFYUI_FP16_UNET:-0}" == "1" ]]; then
    COMFYUI_ARGS+=(--fp16-unet)
  fi

  if [[ "${SHADOW_COMFYUI_CACHE_NONE:-0}" == "1" ]]; then
    COMFYUI_ARGS+=(--cache-none)
  fi

  if [[ -n "${SHADOW_COMFYUI_EXTRA_ARGS:-}" ]]; then
    # shellcheck disable=SC2206
    local extra=(${SHADOW_COMFYUI_EXTRA_ARGS})
    COMFYUI_ARGS+=("${extra[@]}")
  fi
}

PYTHON_BIN="${PYTHON_BIN:-python3}"
