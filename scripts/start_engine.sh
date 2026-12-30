#!/usr/bin/env bash
# Inicia o ComfyUI em primeiro plano (Ctrl+C para encerrar).
# Uso: ./scripts/start_engine.sh [argumentos extras do ComfyUI]

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"

COMFYUI_HOST="${SHADOW_COMFYUI_HOST:-127.0.0.1}"
COMFYUI_PORT="${SHADOW_COMFYUI_PORT:-8188}"

ENGINE_PYTHON="$ENGINE_VENV/bin/python"
MODEL_FILE="${SHADOW_MODELS_DIR:-$COMFYUI_DIR/models/checkpoints}/v1-5-pruned-emaonly.safetensors"

if [[ ! -x "$ENGINE_PYTHON" || ! -f "$COMFYUI_DIR/main.py" ]]; then
  fail "ComfyUI não está instalado. Rode ./scripts/install_engine.sh primeiro."
fi

if [[ ! -f "$MODEL_FILE" ]]; then
  warn "Checkpoint SD 1.5 não encontrado em $MODEL_FILE. Rode ./scripts/download_model.sh."
fi

log "Iniciando ComfyUI em http://$COMFYUI_HOST:$COMFYUI_PORT (sem --force-fp16)."
cd "$COMFYUI_DIR"
exec "$ENGINE_PYTHON" main.py --listen "$COMFYUI_HOST" --port "$COMFYUI_PORT" "$@"
