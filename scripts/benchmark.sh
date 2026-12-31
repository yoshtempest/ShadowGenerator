#!/usr/bin/env bash
# Benchmark opcional e leve via API para medir tempo real e consumo de memória.
# NÃO roda automaticamente nos testes. Requer ./scripts/start.sh ativo.
# Uso: ./scripts/benchmark.sh [--standard]

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"

require_command curl "Instale o curl."
require_command python3 "Instale o python3."

BACKEND_URL="${SHADOW_BACKEND_URL:-http://${SHADOW_HOST:-127.0.0.1}:${SHADOW_PORT:-8000}}"
INCLUDE_STANDARD=0
if [[ "${1:-}" == "--standard" ]]; then
  INCLUDE_STANDARD=1
fi

if ! is_http_up "$BACKEND_URL/api/health"; then
  fail "Backend não responde em $BACKEND_URL. Suba com ./scripts/start.sh antes."
fi

run_case() {
  local label="$1"
  local payload="$2"
  log "Executando benchmark: $label"
  local response gen_id
  response="$(curl -fsS -X POST "$BACKEND_URL/api/generations" \
    -H 'Content-Type: application/json' \
    -d "$payload")"
  gen_id="$(python3 -c 'import json,sys; print(json.loads(sys.argv[1])["id"])' "$response")"

  while true; do
    sleep 2
    local state status stage progress
    state="$(curl -fsS "$BACKEND_URL/api/generations/$gen_id")"
    status="$(python3 -c 'import json,sys; d=json.loads(sys.argv[1]); print(d["status"])' "$state")"
    stage="$(python3 -c 'import json,sys; d=json.loads(sys.argv[1]); print(d.get("stage_label") or d.get("stage",""))' "$state")"
    progress="$(python3 -c 'import json,sys; d=json.loads(sys.argv[1]); print(d["progress"])' "$state")"
    printf '  [%s] status=%s stage=%s progress=%s%%\n' "$label" "$status" "$stage" "$progress"
    if [[ "$status" == "completed" || "$status" == "failed" || "$status" == "cancelled" ]]; then
      python3 - "$label" "$state" <<'PY'
import json, sys
label, raw = sys.argv[1], sys.argv[2]
data = json.loads(raw)
metrics = data.get("metrics") or {}
print(f"Resultado [{label}]: status={data['status']} tempo_total={metrics.get('total_duration_s')}s")
print(f"  estágios={metrics.get('stage_durations_s')} tiled_vae={metrics.get('tiled_vae')}")
print(f"  min_ram_disp={metrics.get('min_ram_available_mb')}MB max_swap={metrics.get('max_swap_used_mb')}MB")
if data.get("error"):
    print(f"  erro={data['error']}")
PY
      break
    fi
  done
}

run_case "512x512 Rápida (20 passos)" '{
  "prompt": "medieval warrior wearing ornate golden armor, dramatic cinematic lighting, sharp focus",
  "negative_prompt": "low quality, blurry, watermark",
  "width": 512,
  "height": 512,
  "steps": 20,
  "cfg": 7.0,
  "seed": 4242,
  "hires_fix": false,
  "upscale_factor": 0
}'

if [[ "$INCLUDE_STANDARD" -eq 1 ]]; then
  run_case "512x768 Padrão (20+12 passos, Hires 1.5x)" '{
    "prompt": "medieval warrior wearing ornate golden armor, dramatic cinematic lighting, sharp focus",
    "negative_prompt": "low quality, blurry, watermark",
    "width": 512,
    "height": 768,
    "steps": 20,
    "cfg": 7.0,
    "seed": 4243,
    "hires_fix": true,
    "hires_scale": 1.5,
    "hires_denoise": 0.45,
    "hires_steps": 12,
    "upscale_factor": 0
  }'
fi
