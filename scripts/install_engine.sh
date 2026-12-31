#!/usr/bin/env bash
# Instala o ComfyUI (versão fixada) e seu ambiente isolado em engine/venv.
# Não altera o Python global do sistema: usa Python 3.12 gerenciado pelo uv.

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"

COMFYUI_REPO="${COMFYUI_REPO:-https://github.com/comfyanonymous/ComfyUI.git}"
COMFYUI_COMMIT="${COMFYUI_COMMIT:-908b255d84823bcd8449ce149bdd1ef3706a6490}" # v0.50.0
PYTORCH_INDEX="${PYTORCH_INDEX:-https://download.pytorch.org/whl/cu130}"

require_command uv "Instale o uv: https://docs.astral.sh/uv/getting-started/installation/"
require_command git "Instale o git (sudo apt install git)."

mkdir -p "$ENGINE_DIR"

if [[ ! -d "$COMFYUI_DIR" ]]; then
  log "Clonando ComfyUI em $COMFYUI_DIR..."
  git clone "$COMFYUI_REPO" "$COMFYUI_DIR"
else
  log "ComfyUI já existe em $COMFYUI_DIR; mantendo a instalação atual."
fi

if [[ -d "$COMFYUI_DIR/.git" ]]; then
  current_commit="$(git -C "$COMFYUI_DIR" rev-parse HEAD 2>/dev/null || true)"
  if [[ "$current_commit" != "$COMFYUI_COMMIT" ]]; then
    if [[ -z "$(git -C "$COMFYUI_DIR" status --porcelain)" ]]; then
      log "Ajustando ComfyUI para a versão fixada v0.50.0 ($COMFYUI_COMMIT)..."
      git -C "$COMFYUI_DIR" checkout --detach "$COMFYUI_COMMIT"
    else
      warn "ComfyUI está em outra revisão e possui alterações locais; não vou alterar o checkout."
    fi
  fi
fi

if [[ ! -x "$ENGINE_VENV/bin/python" ]]; then
  log "Criando ambiente virtual do motor com Python 3.12 (uv)..."
  uv venv --python 3.12 "$ENGINE_VENV"
else
  log "Ambiente do motor já existe em $ENGINE_VENV."
fi

log "Instalando PyTorch 2.10.0 + torchvision 0.25.0 (CUDA 13.0 / cu130)..."
log "No Ubuntu 26.04 com GTX 1660, cu130 foi bem mais rápido que cu128 neste ambiente."
uv pip install --python "$ENGINE_VENV/bin/python" \
  --index-url "$PYTORCH_INDEX" \
  "torch==2.10.0+cu130" "torchvision==0.25.0+cu130"

log "Instalando dependências do ComfyUI..."
uv pip install --python "$ENGINE_VENV/bin/python" -r "$COMFYUI_DIR/requirements.txt"

log "Verificando instalação do PyTorch..."
"$ENGINE_VENV/bin/python" - <<'PY'
import torch

print(f"torch {torch.__version__} | CUDA {torch.version.cuda} | disponível: {torch.cuda.is_available()}")
if torch.cuda.is_available():
    print(f"GPU: {torch.cuda.get_device_name(0)}")
else:
    print("Aviso: CUDA não está disponível. Verifique o driver NVIDIA (nvidia-smi).")
PY

cat <<'EOF'

ComfyUI instalado em engine/ComfyUI com ambiente em engine/venv.

Importante:
  - NÃO use --force-fp16 na GTX 1660: neste ambiente isso gerou imagens pretas/vazias.
  - Baixe os modelos com ./scripts/download_models.sh e inicie com ./scripts/start_engine.sh.
EOF
