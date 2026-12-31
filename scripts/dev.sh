#!/usr/bin/env bash
# Ambiente de desenvolvimento: ComfyUI + backend (uvicorn --reload) + Vite (5173).
# Uso: ./scripts/dev.sh

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"

require_command curl "Instale o curl (sudo apt install curl)."
require_command uv "Instale o uv: https://docs.astral.sh/uv/getting-started/installation/"
require_command npm "Instale o Node.js 22 LTS."

BACKEND_HOST="${SHADOW_HOST:-127.0.0.1}"
BACKEND_PORT="${SHADOW_PORT:-8000}"
COMFYUI_HOST="${SHADOW_COMFYUI_HOST:-127.0.0.1}"
COMFYUI_PORT="${SHADOW_COMFYUI_PORT:-8188}"
COMFYUI_URL="${SHADOW_COMFYUI_URL:-http://$COMFYUI_HOST:$COMFYUI_PORT}"
FRONTEND_PORT="${SHADOW_FRONTEND_PORT:-5173}"

MEMORY_PROFILE="$(resolve_memory_profile)"
export SHADOW_MEMORY_PROFILE="$MEMORY_PROFILE"
mkdir -p "$RUN_DIR"

BACKEND_PID=""
FRONTEND_PID=""
STARTED_COMFY=""

cleanup() {
  trap - EXIT INT TERM
  if [[ -n "$FRONTEND_PID" ]]; then
    stop_process_tree "$FRONTEND_PID" "Vite" 5
  fi
  if [[ -n "$BACKEND_PID" ]]; then
    stop_process_tree "$BACKEND_PID" "Backend" 5
  fi
  if [[ -n "$STARTED_COMFY" ]]; then
    log "Encerrando ComfyUI iniciado pelo dev.sh (PID $STARTED_COMFY)..."
    stop_process_tree "$STARTED_COMFY" "ComfyUI" 10
  fi
  wait 2>/dev/null || true
}
trap cleanup EXIT INT TERM

log "Perfil de memória detectado: $MEMORY_PROFILE"

if is_http_up "$COMFYUI_URL/api/system_stats"; then
  log "Usando ComfyUI já ativo em $COMFYUI_URL."
else
  if [[ ! -x "$ENGINE_VENV/bin/python" || ! -f "$COMFYUI_DIR/main.py" ]]; then
    fail "ComfyUI não instalado. Rode ./scripts/install_engine.sh."
  fi
  build_comfyui_args "$COMFYUI_HOST" "$COMFYUI_PORT" "$MEMORY_PROFILE"
  log "Iniciando ComfyUI em $COMFYUI_URL (${COMFYUI_ARGS[*]})..."
  (
    cd "$COMFYUI_DIR"
    exec "$ENGINE_VENV/bin/python" main.py "${COMFYUI_ARGS[@]}"
  ) >"$RUN_DIR/comfyui-dev.log" 2>&1 &
  STARTED_COMFY=$!
  if ! wait_for_http "$COMFYUI_URL/api/system_stats" 90 "ComfyUI"; then
    fail "ComfyUI não respondeu. Veja $RUN_DIR/comfyui-dev.log."
  fi
fi

log "Iniciando backend (reload) em http://$BACKEND_HOST:$BACKEND_PORT..."
(
  cd "$BACKEND_DIR"
  exec env SHADOW_MEMORY_PROFILE="$MEMORY_PROFILE" \
    uv run uvicorn app.main:app --host "$BACKEND_HOST" --port "$BACKEND_PORT" --reload
) > >(tee "$RUN_DIR/backend-dev.log") 2>&1 &
BACKEND_PID=$!

log "Iniciando Vite em http://127.0.0.1:$FRONTEND_PORT..."
(
  cd "$FRONTEND_DIR"
  exec npm run dev -- --host 127.0.0.1 --port "$FRONTEND_PORT"
) > >(tee "$RUN_DIR/frontend-dev.log") 2>&1 &
FRONTEND_PID=$!

cat <<EOF

Desenvolvimento ativo (perfil $MEMORY_PROFILE):
  Frontend (Vite): http://127.0.0.1:$FRONTEND_PORT
  Backend (API):   http://$BACKEND_HOST:$BACKEND_PORT
  Docs da API:     http://$BACKEND_HOST:$BACKEND_PORT/api/docs
  ComfyUI:         $COMFYUI_URL

Logs separados em .run/{comfyui-dev,backend-dev,frontend-dev}.log
Pressione Ctrl+C para encerrar todos os processos.
EOF

wait -n "$BACKEND_PID" "$FRONTEND_PID"
