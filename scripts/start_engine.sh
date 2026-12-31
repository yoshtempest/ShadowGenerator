#!/usr/bin/env bash
# Inicia o ComfyUI em primeiro plano (Ctrl+C para encerrar).
# Uso: ./scripts/start_engine.sh [argumentos extras do ComfyUI]

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"

COMFYUI_HOST="${SHADOW_COMFYUI_HOST:-127.0.0.1}"
COMFYUI_PORT="${SHADOW_COMFYUI_PORT:-8188}"

ENGINE_PYTHON="$ENGINE_VENV/bin/python"
MODELS_PATH="${SHADOW_MODELS_DIR:-$COMFYUI_DIR/models/checkpoints}"

if [[ ! -x "$ENGINE_PYTHON" || ! -f "$COMFYUI_DIR/main.py" ]]; then
  fail "ComfyUI não está instalado. Rode ./scripts/install_engine.sh primeiro."
fi

shopt -s nullglob
checkpoints=("$MODELS_PATH"/*.safetensors "$MODELS_PATH"/*.ckpt "$MODELS_PATH"/*.pt "$MODELS_PATH"/*.pth)
shopt -u nullglob
if [[ ${#checkpoints[@]} -eq 0 ]]; then
  warn "Nenhum checkpoint encontrado em $MODELS_PATH. Rode ./scripts/download_models.sh."
fi

MEMORY_PROFILE="$(resolve_memory_profile)"
build_comfyui_args "$COMFYUI_HOST" "$COMFYUI_PORT" "$MEMORY_PROFILE"

log "Iniciando ComfyUI em http://$COMFYUI_HOST:$COMFYUI_PORT (perfil $MEMORY_PROFILE; sem --force-fp16)."
log "Argumentos: ${COMFYUI_ARGS[*]} $*"
cd "$COMFYUI_DIR"
exec "$ENGINE_PYTHON" main.py "${COMFYUI_ARGS[@]}" "$@"
