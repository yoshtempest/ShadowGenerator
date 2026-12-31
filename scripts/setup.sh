#!/usr/bin/env bash
# Prepara backend (venv Python 3.12 com uv) e frontend (Node/Vite) sem alterar o Python global.

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"

require_command uv "Instale o uv: https://docs.astral.sh/uv/getting-started/installation/"
require_command node "Instale o Node.js 22 LTS (https://nodejs.org/)."
require_command npm "Instale o Node.js 22 LTS (https://nodejs.org/)."

log "Sincronizando dependências do backend (uv sync, Python 3.12)..."
(
  cd "$BACKEND_DIR"
  uv sync
)

log "Instalando dependências do frontend (npm install)..."
(
  cd "$FRONTEND_DIR"
  npm install
)

log "Compilando o frontend para produção (npm run build)..."
(
  cd "$FRONTEND_DIR"
  npm run build
)

cat <<'EOF'

Backend e frontend preparados.

Próximos passos (se ainda não fez):
  ./scripts/install_engine.sh   # instala ComfyUI v0.50.0 + PyTorch cu130 em engine/venv
  ./scripts/download_models.sh  # modelos recomendados + VAE + upscaler (SHA-256)

Depois inicie tudo com:
  ./scripts/start.sh            # sobe ComfyUI + backend em http://127.0.0.1:8000
EOF
