# AGENTS.md — Guia para agentes neste repositório

Este arquivo documenta regras de segurança de hardware, arquitetura, invariantes e comandos essenciais do **ShadowGenerator**. Leia antes de editar código ou rodar comandos.

---

## 1. Segurança de hardware (PRIORIDADE MÁXIMA)

O computador alvo tem **~8 GB de RAM total**, **~2 GB de swap** e **GPU NVIDIA GTX 1660 SUPER (6 GB VRAM)** no Ubuntu 26.04.1 LTS.

- **NUNCA sobrecarregue a máquina durante testes automatizados:** não dispare gerações pesadas no ComfyUI (Hires 2×, upscale, lotes) nem rode processos concorrentes pesados de GPU/build.
- **Testes automatizados NÃO usam GPU nem ComfyUI:** sempre valide com `./scripts/run_tests.sh` (backend usa `FakeEngine` em memória; frontend usa Vitest em Node).
- **NUNCA use `--force-fp16` nem `--fp16-vae` no ComfyUI:** causam imagens pretas/vazias na GTX 1660 SUPER. Mantenha `--reserve-vram 0.5` e `--disable-pinned-memory` no perfil `low` (evita travar ~3,1 GB de RAM fora do swap). `--fp16-unet` é opt-in (`SHADOW_COMFYUI_FP16_UNET=1`) e deve ser validado visualmente.
- **Não altere o Python global do sistema (3.14):** o backend usa `backend/.venv` (Python 3.12 via `uv`) e o ComfyUI usa `engine/venv` (Python 3.12 via `uv` com PyTorch `2.10.0+cu130`).
- **Meta do usuário:** imagens em alta qualidade, sem travar o desktop, em **≤ 1 minuto** (`512×512` Rápida em ~15–25 s; `512×512` Padrão com Hires 1,5× 20+12 passos em ~40–55 s).

---

## 2. Arquitetura em resumo

- **Backend (`backend/app/`):** FastAPI + Pydantic v2 + SQLAlchemy async (SQLite WAL em `data/shadow.db`) + `httpx` + WebSocket (`/ws`).
  - `config.py` / `constants.py` / `system_info.py`: configurações `SHADOW_*`, limites e detecção automática de RAM/VRAM (`memory_profile`: `low` para <12 GB RAM ou ≤6 GB VRAM, ou `balanced`).
  - `quality.py`: `ProfileLimits` (`LOW_MEMORY_LIMITS` vs `BALANCED_LIMITS`), `RenderPlan`, `should_use_tiled_vae`, `estimate_generation_cost`, `validate_profile_constraints`.
  - `styles.py`: presets de estilo em inglês com `clean_prompt` (remove duplicatas/buzzwords repetidas) e `compose_prompt` (nunca duplica termos já presentes no prompt).
  - `engine/workflows/`:
    - `sd15_txt2img.py`: grafo `sd15_txt2img@4` / `sd15_img2img@1`. Nós base `1..7` estáveis (`7` = `SaveImage`), extras `8..17` (VAE, CLIP skip, LoRAs, Hires, upscale) e `18..28` (`FreeU_V2`, `PerturbedAttentionGuidance`, `RescaleCFG`, **Pixel-Space Hires Fix** com `ImageUpscaleWithModel` + `VAEEncodeTiled`, e `img2img` via `LoadImage`).
    - `sdxl_txt2img.py`: grafo `sdxl_txt2img@1` (`CLIPTextEncodeSDXL`, `VAEDecodeTiled` sempre ativo, detecção de checkpoints Lightning/Turbo).
    - `image_upscale.py`: grafo `image_upscale@1` para **Aprimorar HD (2×)** sob demanda (`POST /api/images/{id}/upscale`) com refino opcional.
  - `engine/comfy_client.py` & `comfy_engine.py`: cliente REST (`/api/...`, incluindo `/api/upload/image` e `/api/free`) + WS do ComfyUI, rastreia nó em execução (`executing`), emite estágios, watchdog de timeout global e sem progresso.
  - `services/storage.py`: `thumbnail_size=640`, `thumbnail_quality=88` e Unsharp Mask sutil opcional (`sharpen=True`).
  - `services/tempest_search.py`: integração opcional com **Tempest-AI** (`https://ai.buscar.app.br`, `GET /api/searxng/search`, `POST /api/extract`, `POST /api/openai/v1/chat/completions`, cache TTL 15 min) para enriquecer prompts desconhecidos pelo modelo local com detalhes visuais concretos.
  - `services/models.py`: escaneia checkpoints (SD 1.5 + SDXL + `is_fast_model`), VAEs (nunca aplica VAE SD 1.5 em SDXL), upscalers com seleção por estilo (`RealESRGAN_x2plus`, `RealESRGAN_x4plus_anime_6B`, `4x-UltraSharp`, `RealESRGAN_x4plus`), LoRAs e `models/embeddings/`.
  - `services/generation_queue.py`: fila com 1 worker, single-flight lock + histerese (3 falhas + grace period 25 s) no health check, estado `busy`, progresso por estágios limitado a **99%** até `storage.save` concluir, métricas por etapa em `Generation.params["metrics"]` e recuperação de órfãos no startup.
  - `api/routes_system.py`: `GET /api/health` (inclui `system.profile`, `system.limits` e `tempest.configured`), `GET /api/models`, `POST /api/prompts/research` e alias leve `GET /health`.
- **Frontend (`frontend/src/`):** React 19 + TypeScript + Vite + CSS Modules; build estático em `frontend/dist` servido pelo FastAPI em `/`.
  - `lib/constants.ts`, `lib/form.ts`, `lib/validation.ts`: espelham limites do backend, estimativa de tempo/VRAM/RAM e avisos não bloqueantes (CFG > 9, passos > 45, `transparent background`).
  - `hooks/studioReducer.ts`, `hooks/useStudio.ts`, `hooks/useToasts.ts`: estado puro, eventos `generation.stage`/`generation.progress` (cap de 99% enquanto `running`), deduplicação/cooldown de toasts, separação clara entre WebSocket do backend e motor ComfyUI.
  - `components/`: `Header` (exibe `Motor ocupado`), `EngineBanner`, `Composer` (estimativa + confirmação de jobs pesados > 150 s), `Viewer` (estágio atual + tempo decorrido/estimado), `Gallery`, `Lightbox`.
- **Scripts (`scripts/`):** `common.sh`, `start.sh`, `stop.sh`, `start_engine.sh`, `dev.sh`, `run_tests.sh`, `download_models.sh`, `benchmark.sh` (opcional, manual).

---

## 3. Invariantes importantes

1. **Espelhamento Backend ↔ Frontend:** qualquer alteração em limites, padrões (`DEFAULT_STEPS=20`, `DEFAULT_HIRES_STEPS=12`, `MAX_CFG=12`), presets de qualidade ou fórmulas de `RenderPlan` / `estimate_generation_cost` deve ser mantida em sincronia entre `backend/app/{constants,quality}.py` e `frontend/src/lib/{constants,form,validation}.ts`.
2. **Progresso 100% só após salvar:** jamais publicar `progress = 100` enquanto `status == "running"`. Cancelamentos e jobs órfãos recuperados nunca devem ficar em `100%` sem imagem.
3. **Sem migrações destrutivas de SQLite:** não há Alembic ainda (`Base.metadata.create_all`). Novos metadados por geração devem ir no JSON `Generation.params` (lembrando de reatribuir um novo `dict` via `_with_params` para o SQLAlchemy detectar a mutação).
4. **ComfyUI `VAEDecodeTiled` (v0.50.0):** exige obrigatoriamente `tile_size`, `overlap`, `temporal_size` e `temporal_overlap` em `inputs`.
5. **Idiomas:** interface, mensagens de erro, comentários e docs em **pt-BR**; prompts de exemplo, negativos padrão e sufixos de estilo em **inglês** (melhor aderência no CLIP do SD 1.5).
6. **Build do frontend:** sempre rode `cd frontend && npm run build` após editar `frontend/src/` para atualizar `frontend/dist/` (servido em `http://127.0.0.1:8000/`).

---

## 4. Comandos essenciais

```bash
# Validação completa (ruff + pytest + tsc + vitest) — rápido (~15s), sem GPU
./scripts/run_tests.sh

# Build de produção do frontend (atualiza frontend/dist)
cd frontend && npm run build

# Operação local (detecta perfil low automaticamente em 6 GB VRAM / 8 GB RAM)
./scripts/start.sh
./scripts/stop.sh

# Desenvolvimento (ComfyUI + uvicorn --reload + Vite)
./scripts/dev.sh

# Benchmark manual opcional (requer start.sh ativo; cuidado com a RAM)
./scripts/benchmark.sh            # só 512x512 Rápida (~20s)
./scripts/benchmark.sh --standard # inclui 512x768 Padrão
```

---

## 5. Convenções de Git

- Trabalhe diretamente na branch atual (`main`) salvo pedido contrário; **não** crie branches nem PRs sem solicitação.
- Nunca versione `.run/`, `data/`, `engine/`, `.env`, `frontend/node_modules/` ou caches.
- Faça commits pequenos, descritivos e com `./scripts/run_tests.sh` passando.
