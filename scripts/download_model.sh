#!/usr/bin/env bash
# Compatibilidade: baixa apenas o checkpoint base Stable Diffusion 1.5.
# Prefira ./scripts/download_models.sh, que instala o conjunto recomendado
# (DreamShaper 8, Realistic Vision V6.0, VAE e Real-ESRGAN) com SHA-256.

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"

warn "download_model.sh foi mantido por compatibilidade. Use ./scripts/download_models.sh para o conjunto recomendado."
exec "$SCRIPT_DIR/download_models.sh" --only base_sd15
