#!/usr/bin/env bash
# Sobe ComfyUI e backend em segundo plano, com logs e PIDs em .run/.
# Uso: ./scripts/start.sh && ./scripts/stop.sh

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"

require_command curl "Instale o curl (sudo apt install curl)."

BACKEND_HOST="${SHADOW_HOST:-127.0.0.1}"
BACKEND_PORT="${SHADOW_PORT:-8000}"
COMFYUI_HOST="${SHADOW_COMFYUI_HOST:-127.0.0.1}"
COMFYUI_PORT="${SHADOW_COMFYUI_PORT:-8188}"
COMFYUI_URL="${SHADOW_COMFYUI_URL:-http://$COMFYUI_HOST:$COMFYUI_PORT}"
BACKEND_URL="http://$BACKEND_HOST:$BACKEND_PORT"

BACKEND_PID_FILE="$RUN_DIR/backend.pid"
COMFYUI_PID_FILE="$RUN_DIR/comfyui.pid"
BACKEND_LOG="$RUN_DIR/backend.log"
COMFYUI_LOG="$RUN_DIR/comfyui.log"

MEMORY_PROFILE="$(resolve_memory_profile)"
RAM_MB="$(detect_ram_total_mb)"
VRAM_MB="$(detect_vram_total_mb)"
export SHADOW_MEMORY_PROFILE="$MEMORY_PROFILE"

if [[ "$MEMORY_PROFILE" == "low" ]]; then
  log "Perfil conservador ativo (6 GB VRAM / 8 GB RAM — RAM: ${RAM_MB:-?} MB, VRAM: ${VRAM_MB:-?} MB)."
  log "Limites de segurança e VAE tiled habilitados para evitar travamentos do desktop."
else
  log "Perfil de memória: $MEMORY_PROFILE (RAM: ${RAM_MB:-?} MB, VRAM: ${VRAM_MB:-?} MB)."
fi

mkdir -p "$RUN_DIR"

# ---------------------------------------------------------------- frontend
if [[ ! -f "$FRONTEND_DIR/dist/index.html" ]]; then
  require_command npm "Instale o Node.js 22 LTS ou rode ./scripts/setup.sh."
  log "Frontend compilado não encontrado; executando npm run build..."
  (cd "$FRONTEND_DIR" && npm run build)
fi

# ---------------------------------------------------------------- ComfyUI
if is_http_up "$COMFYUI_URL/api/system_stats"; then
  log "ComfyUI já responde em $COMFYUI_URL."
elif pid_is_running "$COMFYUI_PID_FILE"; then
  log "ComfyUI já está iniciando (PID $(cat "$COMFYUI_PID_FILE")); aguardando..."
else
  if [[ ! -x "$ENGINE_VENV/bin/python" || ! -f "$COMFYUI_DIR/main.py" ]]; then
    fail "ComfyUI não instalado. Rode ./scripts/install_engine.sh."
  fi
  build_comfyui_args "$COMFYUI_HOST" "$COMFYUI_PORT" "$MEMORY_PROFILE"
  log "Iniciando ComfyUI em $COMFYUI_URL (${COMFYUI_ARGS[*]})..."
  start_detached "$COMFYUI_PID_FILE" "$COMFYUI_LOG" \
    env -C "$COMFYUI_DIR" "$ENGINE_VENV/bin/python" main.py "${COMFYUI_ARGS[@]}"
fi

if ! is_http_up "$COMFYUI_URL/api/system_stats"; then
  if ! wait_for_http "$COMFYUI_URL/api/system_stats" 90 "ComfyUI"; then
    fail "ComfyUI não respondeu. Veja o log em $COMFYUI_LOG."
  fi
fi
log "ComfyUI online em $COMFYUI_URL."

# ---------------------------------------------------------------- backend
if is_http_up "$BACKEND_URL/api/health"; then
  log "Backend já responde em $BACKEND_URL."
elif pid_is_running "$BACKEND_PID_FILE"; then
  log "Backend já está iniciando (PID $(cat "$BACKEND_PID_FILE")); aguardando..."
else
  if [[ ! -x "$BACKEND_DIR/.venv/bin/python" ]]; then
    fail "Ambiente do backend não encontrado. Rode ./scripts/setup.sh."
  fi
  log "Iniciando backend em $BACKEND_URL (perfil $MEMORY_PROFILE)..."
  start_detached "$BACKEND_PID_FILE" "$BACKEND_LOG" \
    env -C "$BACKEND_DIR" SHADOW_MEMORY_PROFILE="$MEMORY_PROFILE" \
    "$BACKEND_DIR/.venv/bin/python" -m app
fi

if ! is_http_up "$BACKEND_URL/api/health"; then
  if ! wait_for_http "$BACKEND_URL/api/health" 45 "backend"; then
    fail "Backend não respondeu. Veja o log em $BACKEND_LOG."
  fi
fi

cat <<EOF

ShadowGenerator em execução:
  Aplicação:           $BACKEND_URL
  Documentação da API: $BACKEND_URL/api/docs
  ComfyUI:             $COMFYUI_URL
  Perfil de memória:   $MEMORY_PROFILE

Logs:
  $BACKEND_LOG
  $COMFYUI_LOG

Para encerrar: ./scripts/stop.sh
EOF
