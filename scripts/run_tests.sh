#!/usr/bin/env bash
# Executa lint e testes do backend e typecheck/testes do frontend.

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"

require_command uv "Instale o uv: https://docs.astral.sh/uv/getting-started/installation/"
require_command npm "Instale o Node.js 22 LTS."

log "Backend: ruff check..."
(
  cd "$BACKEND_DIR"
  uv run ruff check app tests
)

log "Backend: pytest..."
(
  cd "$BACKEND_DIR"
  uv run pytest -q
)

log "Frontend: typecheck..."
(
  cd "$FRONTEND_DIR"
  npm run typecheck
)

log "Frontend: testes (vitest)..."
(
  cd "$FRONTEND_DIR"
  npm run test
)

log "Todos os testes passaram."
