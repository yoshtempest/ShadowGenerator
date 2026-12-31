#!/usr/bin/env bash
# Baixa os modelos e assets curados do ShadowGenerator com verificação SHA-256.
#
# Uso:
#   ./scripts/download_models.sh                 # conjunto recomendado (2 checkpoints + VAE + upscaler)
#   ./scripts/download_models.sh --all           # inclui também o checkpoint base SD 1.5 (~4,3 GB)
#   ./scripts/download_models.sh --only vae      # baixa apenas itens específicos (separados por vírgula)
#   ./scripts/download_models.sh --list          # mostra o catálogo, tamanhos, licenças e checksums
#
# Itens: dreamshaper, realistic_vision, base_sd15 (alias: base), vae, realesrgan_x2, realesrgan_anime, realesrgan

source "$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)/common.sh"

require_command curl "Instale o curl (sudo apt install curl)."
require_command sha256sum "Instale coreutils (sudo apt install coreutils)."

ASSETS_ROOT="${SHADOW_ASSETS_ROOT:-${SHADOW_COMFYUI_DIR:-$COMFYUI_DIR}/models}"
CHECKPOINT_DIR="${SHADOW_MODELS_DIR:-$ASSETS_ROOT/checkpoints}"
VAE_DIR="$ASSETS_ROOT/vae"
UPSCALE_DIR="$ASSETS_ROOT/upscale_models"

RECOMMENDED_ITEMS=(dreamshaper realistic_vision vae realesrgan_x2 realesrgan_anime realesrgan)
ALL_ITEMS=(dreamshaper realistic_vision base_sd15 vae realesrgan_x2 realesrgan_anime realesrgan)

normalize_key() {
  case "$1" in
    base|sd15|sd15_base|base_sd15|v1-5-pruned-emaonly) printf 'base_sd15' ;;
    dreamshaper|dreamshaper_8|dreamshaper-8) printf 'dreamshaper' ;;
    realistic_vision|realistic-vision|realistic|realistic_vision_v6) printf 'realistic_vision' ;;
    vae|vae_ft_mse|vae-ft-mse) printf 'vae' ;;
    realesrgan_x2|x2|x2plus|realesrgan-x2) printf 'realesrgan_x2' ;;
    realesrgan_anime|anime|anime_6b|realesrgan-anime) printf 'realesrgan_anime' ;;
    realesrgan|real-esrgan|upscaler|esrgan) printf 'realesrgan' ;;
    *) printf '%s' "$1" ;;
  esac
}

# Formato: filename|diretorio|url|sha256|tamanho|licenca|descricao
catalog_entry() {
  case "$(normalize_key "$1")" in
    dreamshaper)
      printf '%s\n' 'DreamShaper_8_pruned.safetensors|'"$CHECKPOINT_DIR"'|https://huggingface.co/Lykon/DreamShaper/resolve/main/DreamShaper_8_pruned.safetensors|879db523c30d3b9017143d56705015e15a2cb5628762c11d086fed9538abd7fd|2,0 GB|CreativeML OpenRAIL-M|DreamShaper 8: versátil (fantasia, ilustração, retratos)'
      ;;
    realistic_vision)
      printf '%s\n' 'Realistic_Vision_V6.0_NV_B1_fp16.safetensors|'"$CHECKPOINT_DIR"'|https://huggingface.co/SG161222/Realistic_Vision_V6.0_B1_noVAE/resolve/main/Realistic_Vision_V6.0_NV_B1_fp16.safetensors|c48bfd159cd7a6507b128685e963c398fa72399cefafaf603781df50ce836cc7|2,0 GB|CreativeML OpenRAIL-M|Realistic Vision V6.0 B1: fotorrealismo e retratos'
      ;;
    base_sd15)
      printf '%s\n' 'v1-5-pruned-emaonly.safetensors|'"$CHECKPOINT_DIR"'|https://huggingface.co/stable-diffusion-v1-5/stable-diffusion-v1-5/resolve/main/v1-5-pruned-emaonly.safetensors|6ce0161689b3853acaa03779ec93eafe75a02f4ced659bee03f50797806fa2fa|4,0 GB|CreativeML OpenRAIL-M|Stable Diffusion 1.5 base: comparação e compatibilidade'
      ;;
    vae)
      printf '%s\n' 'vae-ft-mse-840000-ema-pruned.safetensors|'"$VAE_DIR"'|https://huggingface.co/stabilityai/sd-vae-ft-mse-original/resolve/main/vae-ft-mse-840000-ema-pruned.safetensors|735e4c3a447a3255760d7f86845f09f937809baa529c17370d83e4c3758f3c75|335 MB|CreativeML OpenRAIL-M|VAE MSE 840000: cor, contraste e rostos'
      ;;
    realesrgan_x2)
      printf '%s\n' 'RealESRGAN_x2plus.pth|'"$UPSCALE_DIR"'|https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.1/RealESRGAN_x2plus.pth|49fafd45f8fd7aa8d31ab2a22d14d91b536c34494a5cfe31eb5d89c2fa266abb|67 MB|BSD-3-Clause (Real-ESRGAN)|Real-ESRGAN x2plus: upscale 2x rápido e nítido (ideal para Pixel-Space Hires e Aprimorar HD)'
      ;;
    realesrgan_anime)
      printf '%s\n' 'RealESRGAN_x4plus_anime_6B.pth|'"$UPSCALE_DIR"'|https://github.com/xinntao/Real-ESRGAN/releases/download/v0.2.2.4/RealESRGAN_x4plus_anime_6B.pth|f872d837d3c90ed2e05227bed711af5671a6fd1c9f7d7e91c911a61f155e99da|18 MB|BSD-3-Clause (Real-ESRGAN)|Real-ESRGAN Anime 6B: ultra rápido e preserva line art em anime/ilustrações'
      ;;
    realesrgan)
      printf '%s\n' 'RealESRGAN_x4plus.pth|'"$UPSCALE_DIR"'|https://github.com/xinntao/Real-ESRGAN/releases/download/v0.1.0/RealESRGAN_x4plus.pth|4fa0d38905f75ac06eb49a7951b426670021be3018265fd191d2125df9d682f1|67 MB|BSD-3-Clause (Real-ESRGAN)|Real-ESRGAN x4plus: upscale 4x para fotografia e uso geral'
      ;;
    *)
      return 1
      ;;
  esac
}

list_catalog() {
  local item info filename dir url sha size license description
  printf '%-18s %-48s %-8s %s\n' 'CHAVE' 'ARQUIVO' 'TAMANHO' 'LICENÇA'
  for item in "${ALL_ITEMS[@]}"; do
    info="$(catalog_entry "$item")" || continue
    IFS='|' read -r filename _dir _url sha size license description <<< "$info"
    printf '%-18s %-48s %-8s %s\n' "$item" "$filename" "$size" "$license"
    printf '  %s\n  URL: %s\n  SHA-256: %s\n\n' "$description" "$_url" "$sha"
  done
}

download_asset() {
  local item info filename dir url sha size license description dest partial actual
  item="$(normalize_key "$1")"
  info="$(catalog_entry "$item")" || fail "Item desconhecido no catálogo: $1. Use --list para ver as opções."

  # O base SD 1.5 tem checksum fixo conhecido; garante consistência mesmo se o catálogo mudar.
  if [[ "$item" == 'base_sd15' ]]; then
    local old_sha
    old_sha="$(catalog_entry "$item")"
    info="${info/6ce0161689b3853acaa03779ec93eafe75a02f4ced659bee03f50797806fa2fa/$BASE_SHA256}"
    unset old_sha
  fi

  IFS='|' read -r filename dir url sha size license description <<< "$info"
  dest="$dir/$filename"
  partial="$dest.part"
  mkdir -p "$dir"

  if [[ -f "$dest" ]]; then
    actual="$(sha256sum "$dest" | awk '{print $1}')"
    if [[ "$actual" == "$sha" ]]; then
      log "Já instalado e verificado: $filename"
      return 0
    fi
    fail "O arquivo $dest existe, mas o SHA-256 não confere (obtido $actual). Remova-o ou renomeie e rode novamente."
  fi

  log "Baixando $filename ($size) — $description"
  log "URL: $url"
  log "Licença: $license"
  if ! curl -L --fail --retry 5 --retry-delay 3 -C - -o "$partial" "$url"; then
    fail "Falha no download de $filename. O arquivo parcial foi mantido em $partial para retomar depois."
  fi

  log "Verificando integridade (SHA-256) de $filename..."
  actual="$(sha256sum "$partial" | awk '{print $1}')"
  if [[ "$actual" != "$sha" ]]; then
    rm -f "$partial"
    fail "Checksum inválido para $filename (obtido $actual; esperado $sha). O download foi descartado; tente novamente."
  fi
  mv "$partial" "$dest"
  log "Instalado e verificado: $dest"
}

main() {
  local items=()
  local arg item

  if [[ $# -eq 0 ]]; then
    items=("${RECOMMENDED_ITEMS[@]}")
  else
    while [[ $# -gt 0 ]]; do
      arg="$1"
      case "$arg" in
        -h|--help)
          sed -n '2,12p' "${BASH_SOURCE[0]}" | sed 's/^# \{0,1\}//'
          return 0
          ;;
        --list)
          list_catalog
          return 0
          ;;
        --all)
          items=("${ALL_ITEMS[@]}")
          ;;
        --only)
          shift
          [[ $# -gt 0 ]] || fail "Use --only com uma lista de itens separados por vírgula."
          IFS=',' read -ra extra <<< "$1"
          items+=("${extra[@]}")
          ;;
        --only=*)
          IFS=',' read -ra extra <<< "${arg#--only=}"
          items+=("${extra[@]}")
          ;;
        *)
          fail "Opção desconhecida: $arg. Use --help para ver o uso."
          ;;
      esac
      shift
    done
  fi

  [[ ${#items[@]} -gt 0 ]] || fail "Nenhum item selecionado."

  # Valida toda a lista antes de começar a baixar qualquer arquivo.
  for item in "${items[@]}"; do
    catalog_entry "$item" >/dev/null || fail "Item desconhecido no catálogo: $item. Use --list para ver as opções."
  done

  for item in "${items[@]}"; do
    download_asset "$item"
  done

  cat <<EOF

Download concluído. Modelos e assets verificados:
  Checkpoints:     $CHECKPOINT_DIR
  VAE:             $VAE_DIR
  Upscale models:  $UPSCALE_DIR

Reinicie o motor (./scripts/stop.sh && ./scripts/start.sh) para que o ComfyUI
carregue os novos arquivos, e atualize a lista de modelos na interface.
EOF
}

main "$@"
