#!/usr/bin/env bash
# Baixa o checkpoint Stable Diffusion 1.5 (v1-5-pruned-emaonly) para o ComfyUI.

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"

MODEL_URL="${MODEL_URL:-https://huggingface.co/stable-diffusion-v1-5/stable-diffusion-v1-5/resolve/main/v1-5-pruned-emaonly.safetensors}"
MODEL_SHA256="6ce0161689b3853acaa03779ec93eafe75a02f4ced659bee03f50797806fa2fa"
MODELS_DIR="${SHADOW_MODELS_DIR:-$COMFYUI_DIR/models/checkpoints}"
DEST="$MODELS_DIR/v1-5-pruned-emaonly.safetensors"
PARTIAL="$DEST.part"

require_command curl "Instale o curl (sudo apt install curl)."
require_command sha256sum "Instale coreutils (sudo apt install coreutils)."

mkdir -p "$MODELS_DIR"

if [[ -f "$DEST" ]]; then
  actual="$(sha256sum "$DEST" | awk '{print $1}')"
  if [[ "$actual" == "$MODEL_SHA256" ]]; then
    log "Modelo já baixado e verificado: $DEST"
    exit 0
  fi
  fail "Já existe um arquivo em $DEST com SHA-256 diferente do esperado. Remova-o ou renomeie e rode novamente."
fi

log "Baixando Stable Diffusion 1.5 (~4 GB) para $DEST..."
log "URL: $MODEL_URL"
curl -L --fail --retry 5 --retry-delay 3 -C - -o "$PARTIAL" "$MODEL_URL"

log "Verificando integridade (SHA-256)..."
actual="$(sha256sum "$PARTIAL" | awk '{print $1}')"
if [[ "$actual" != "$MODEL_SHA256" ]]; then
  rm -f "$PARTIAL"
  fail "Checksum inválido (obtido $actual). O download foi descartado; tente novamente."
fi
mv "$PARTIAL" "$DEST"

cat <<EOF

Modelo salvo e verificado em:
  $DEST

Licença do modelo: CreativeML OpenRAIL-M (https://huggingface.co/stable-diffusion-v1-5/stable-diffusion-v1-5).
Inicie o motor com: ./scripts/start_engine.sh
EOF
