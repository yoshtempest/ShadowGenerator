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

BACKEND_PID=""
FRONTEND_PID=""
STARTED_COMFY=""

cleanup() {
  trap - EXIT INT TERM
  if [[ -n "$FRONTEND_PID" ]] && kill -0 "$FRONTEND_PID" 2>/dev/null; then
    kill -TERM "$FRONTEND_PID" 2>/dev/null || true
  fi
  if [[ -n "$BACKEND_PID" ]] && kill -0 "$BACKEND_PID" 2>/dev/null; then
    kill -TERM "$BACKEND_PID" 2>/dev/null || true
  fi
  if [[ -n "$STARTED_COMFY" ]] && kill -0 "$STARTED_COMFY" 2>/dev/null; then
    log "Encerrando ComfyUI iniciado pelo dev.sh (PID $STARTED_COMFY)..."
    kill -TERM "$STARTED_COMFY" 2>/dev/null || true
  fi
  wait 2>/dev/null || true
}
trap cleanup EXIT INT TERM

if is_http_up "$COMFYUI_URL/api/system_stats"; then
  log "Usando ComfyUI já ativo em $COMFYUI_URL."
else
  if [[ ! -x "$ENGINE_VENV/bin/python" || ! -f "$COMFYUI_DIR/main.py" ]]; then
    fail "ComfyUI não instalado. Rode ./scripts/install_engine.sh."
  fi
  log "Iniciando ComfyUI em $COMFYUI_URL..."
  mkdir -p "$RUN_DIR"
  (
    cd "$COMFYUI_DIR"
    exec "$ENGINE_VENV/bin/python" main.py --listen "$COMFYUI_HOST" --port "$COMFYUI_PORT"
  ) >"$RUN_DIR/comfyui-dev.log" 2>&1 &
  STARTED_COMFY=$!
  if ! wait_for_http "$COMFYUI_URL/api/system_stats" 90 "ComfyUI"; then
    fail "ComfyUI não respondeu. Veja $RUN_DIR/comfyui-dev.log."
  fi
fi

log "Iniciando backend (reload) em http://$BACKEND_HOST:$BACKEND_PORT..."
(
  cd "$BACKEND_DIR"
  exec uv run uvicorn app.main:app --host "$BACKEND_HOST" --port "$BACKEND_PORT" --reload
) &
BACKEND_PID=$!

log "Iniciando Vite em http://127.0.0.1:$FRONTEND_PORT..."
(
  cd "$FRONTEND_DIR"
  exec npm run dev -- --host 127.0.0.1 --port "$FRONTEND_PORT"
) &
FRONTEND_PID=$!

cat <<EOF

Desenvolvimento ativo:
  Frontend (Vite): http://127.0.0.1:$FRONTEND_PORT
  Backend (API):   http://$BACKEND_HOST:$BACKEND_PORT
  Docs da API:     http://$BACKEND_HOST:$BACKEND_PORT/api/docs
  ComfyUI:         $COMFYUI_URL

Pressione Ctrl+C para encerrar.
EOF

wait -n "$BACKEND_PID" "$FRONTEND_PID"
