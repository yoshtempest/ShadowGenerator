# Instalação e solução de problemas

Este guia cobre a instalação do ShadowGenerator em **Ubuntu 26.04.1 LTS** com **GTX 1660 (6 GB de VRAM)**, incluindo o que os scripts fazem por baixo dos panos, as decisões de compatibilidade e os problemas mais comuns.

O princípio central é **não alterar o Python global do sistema (3.14.4)**. Backend e ComfyUI usam ambientes virtuais separados com **Python 3.12** criados pelo [`uv`](https://docs.astral.sh/uv/).

## Resumo dos componentes

| Componente | Versão / local | Observações |
| --- | --- | --- |
| Backend | Python 3.12 em `backend/.venv` | FastAPI, Pydantic, SQLAlchemy async, httpx, uvicorn, Pillow |
| Frontend | Node 22 / React 19 em `frontend/` | Build estático em `frontend/dist` |
| ComfyUI | `v0.50.0`, commit `908b255d84823bcd8449ce149bdd1ef3706a6490` em `engine/ComfyUI` | Clonado do repositório oficial |
| PyTorch | `2.10.0+cu130` + `torchvision 0.25.0+cu130` em `engine/venv` | CUDA 13.0; bem mais rápido que `cu128` nesta GTX 1660 |
| Modelos recomendados | `models/checkpoints/DreamShaper_8_pruned.safetensors` (padrão) e `Realistic_Vision_V6.0_NV_B1_fp16.safetensors` | Finetunes SD 1.5, ~2,0 GB cada, CreativeML OpenRAIL-M, SHA-256 verificado |
| Modelo base opcional | `models/checkpoints/v1-5-pruned-emaonly.safetensors` | Stable Diffusion 1.5, ~4,0 GB, baixado com `--all` |
| VAE | `models/vae/vae-ft-mse-840000-ema-pruned.safetensors` | ~335 MB, melhora cor/contraste/rostos |
| Upscaler | `models/upscale_models/RealESRGAN_x4plus.pth` | ~67 MB, upscale 4×, licença BSD-3-Clause |

## 1. Pré-requisitos

### Driver NVIDIA

```bash
nvidia-smi
```

Deve listar a GPU (por exemplo, `NVIDIA GeForce GTX 1660 SUPER`, `6144 MiB`). Se `nvidia-smi` não existir ou falhar, instale o driver proprietário recomendado pelo Ubuntu antes de continuar.

### Ferramentas de linha de comando

```bash
sudo apt update
sudo apt install -y git curl coreutils
```

- **uv**: instale seguindo as instruções oficiais em <https://docs.astral.sh/uv/getting-started/installation/>. O projeto foi validado com `uv 0.13.1`.
- **Node.js 22 LTS + npm**: instale pelo gerenciador de versões de sua preferência (validado com Node `v22.23.3` e npm `12.2.3`).

Não é necessário instalar `python3.12` pelo apt: o `uv` baixa e gerencia um Python 3.12 isolado para os projetos (o sistema permanece com o Python 3.14).

## 2. Instalação pelos scripts

Na raiz do repositório:

```bash
./scripts/setup.sh
./scripts/install_engine.sh
./scripts/download_models.sh
```

Para baixar também o checkpoint base SD 1.5 (~4 GB), use `./scripts/download_models.sh --all`.

### O que `setup.sh` faz

1. Executa `uv sync` em `backend/`. O arquivo `backend/.python-version` fixa Python 3.12; o `uv` cria `backend/.venv` e instala as dependências do `uv.lock`.
2. Executa `npm install` em `frontend/` e `npm run build` para gerar `frontend/dist`.

### O que `install_engine.sh` faz

1. Clona `https://github.com/comfyanonymous/ComfyUI.git` em `engine/ComfyUI` e faz checkout do commit da versão `v0.50.0`.
2. Cria `engine/venv` com Python 3.12 via `uv venv --python 3.12`.
3. Instala PyTorch e torchvision com CUDA 13.0:

   ```bash
   uv pip install --python engine/venv/bin/python \
     --index-url https://download.pytorch.org/whl/cu130 \
     "torch==2.10.0+cu130" "torchvision==0.25.0+cu130"
   ```

4. Instala os requisitos do ComfyUI:

   ```bash
   uv pip install --python engine/venv/bin/python \
     -r engine/ComfyUI/requirements.txt
   ```

5. Verifica `torch.cuda.is_available()` e mostra a GPU detectada.

### O que `download_models.sh` faz

Baixa o **catálogo curado** de modelos e assets para as pastas do ComfyUI (ou para `SHADOW_MODELS_DIR`, no caso dos checkpoints), sempre conferindo SHA-256 antes de mover o arquivo final:

| Chave | Arquivo / pasta | Tamanho | Licença | SHA-256 |
| --- | --- | --- | --- | --- |
| `dreamshaper` | `checkpoints/DreamShaper_8_pruned.safetensors` | 2,0 GB | CreativeML OpenRAIL-M | `879db523c30d3b9017143d56705015e15a2cb5628762c11d086fed9538abd7fd` |
| `realistic_vision` | `checkpoints/Realistic_Vision_V6.0_NV_B1_fp16.safetensors` | 2,0 GB | CreativeML OpenRAIL-M | `c48bfd159cd7a6507b128685e963c398fa72399cefafaf603781df50ce836cc7` |
| `base_sd15` (`base`) | `checkpoints/v1-5-pruned-emaonly.safetensors` | 4,0 GB | CreativeML OpenRAIL-M | `6ce0161689b3853acaa03779ec93eafe75a02f4ced659bee03f50797806fa2fa` |
| `vae` | `vae/vae-ft-mse-840000-ema-pruned.safetensors` | 335 MB | CreativeML OpenRAIL-M | `735e4c3a447a3255760d7f86845f09f937809baa529c17370d83e4c3758f3c75` |
| `realesrgan` | `upscale_models/RealESRGAN_x4plus.pth` | 67 MB | BSD-3-Clause | `4fa0d38905f75ac06eb49a7951b426670021be3018265fd191d2125df9d682f1` |

- **Sem argumentos:** baixa o conjunto recomendado (`dreamshaper`, `realistic_vision`, `vae`, `realesrgan`).
- **`--all`:** inclui também o checkpoint base `base_sd15`.
- **`--only chave1,chave2`:** baixa apenas as chaves indicadas.
- **`--list`:** mostra o catálogo com URLs, tamanhos, licenças e checksums.
- Arquivos já presentes com o checksum correto são mantidos; arquivos com checksum divergente interrompem o script. Downloads parciais ficam em `.part` e usam retomada (`curl -C -`).
- O antigo `./scripts/download_model.sh` continua funcionando como atalho para `--only base_sd15`, mas emite um aviso indicando o novo script.

Depois de baixar modelos novos com o ComfyUI em execução, reinicie o motor (`./scripts/stop.sh && ./scripts/start.sh`) para que ele liste os arquivos e atualize o catálogo na interface. O script não baixa LoRAs: coloque arquivos SD 1.5 em `engine/ComfyUI/models/loras/` (subpastas são aceitas) e reinicie o motor.

## 3. Instalação manual equivalente

Caso prefira executar cada etapa manualmente:

```bash
# --- backend
cd backend
uv sync
cd ..

# --- frontend
cd frontend
npm install
npm run build
cd ..

# --- ComfyUI
git clone https://github.com/comfyanonymous/ComfyUI.git engine/ComfyUI
git -C engine/ComfyUI checkout --detach 908b255d84823bcd8449ce149bdd1ef3706a6490
uv venv --python 3.12 engine/venv
uv pip install --python engine/venv/bin/python \
  --index-url https://download.pytorch.org/whl/cu130 \
  "torch==2.10.0+cu130" "torchvision==0.25.0+cu130"
uv pip install --python engine/venv/bin/python -r engine/ComfyUI/requirements.txt

# --- modelos e assets (recomendado: use o script com verificação SHA-256)
./scripts/download_models.sh

# Equivalente manual para um arquivo (confira o SHA-256 da seção anterior):
mkdir -p engine/ComfyUI/models/checkpoints
curl -L --fail -C - -o engine/ComfyUI/models/checkpoints/DreamShaper_8_pruned.safetensors \
  https://huggingface.co/Lykon/DreamShaper/resolve/main/DreamShaper_8_pruned.safetensors
sha256sum engine/ComfyUI/models/checkpoints/DreamShaper_8_pruned.safetensors
```

### Início manual

```bash
# Terminal 1 — ComfyUI (sem --force-fp16)
cd engine/ComfyUI
../venv/bin/python main.py --listen 127.0.0.1 --port 8188

# Terminal 2 — backend + frontend compilado
cd backend
./.venv/bin/python -m app
```

Acesse `http://127.0.0.1:8000/` e a documentação da API em `http://127.0.0.1:8000/api/docs`.

## 4. Configuração e variáveis de ambiente

Todas as configurações usam o prefixo `SHADOW_` e podem vir de variáveis de ambiente ou de um arquivo `.env` na raiz do projeto (copie `.env.example`). Caminhos relativos são resolvidos pelo diretório de onde o backend é iniciado; prefira caminhos absolutos no `.env`.

| Variável | Padrão | Descrição |
| --- | --- | --- |
| `SHADOW_HOST` | `127.0.0.1` | Interface onde o backend escuta |
| `SHADOW_PORT` | `8000` | Porta do backend |
| `SHADOW_DATA_DIR` | `<raiz>/data` | Banco SQLite (`shadow.db`), imagens e miniaturas |
| `SHADOW_STATIC_DIR` | `<raiz>/frontend/dist` | Build do frontend servido em `/` |
| `SHADOW_COMFYUI_URL` | `http://127.0.0.1:8188` | URL do ComfyUI usada pelo backend |
| `SHADOW_COMFYUI_DIR` | `<raiz>/engine/ComfyUI` | Raiz do ComfyUI (para localizar modelos) |
| `SHADOW_MODELS_DIR` | `<COMFYUI_DIR>/models/checkpoints` | Pasta de checkpoints escaneada. VAE, upscalers e LoRAs são procurados nas pastas irmãs `vae/`, `upscale_models/` e `loras/` em `models/` |
| `SHADOW_DEFAULT_MODEL` | automático | Nome do checkpoint padrão (precisa estar na pasta). Sem a variável, prefere finetunes curados recomendados (DreamShaper 8, Realistic Vision V6.0) e depois qualquer SD 1.5 instalado |
| `SHADOW_DEFAULT_SAMPLER` | `dpmpp_2m` | Amostrador padrão da API (pode ser trocado por geração) |
| `SHADOW_DEFAULT_SCHEDULER` | `karras` | Agendador padrão da API (pode ser trocado por geração) |
| `SHADOW_MEMORY_PROFILE` | `auto` | `auto` (ativa `low` com RAM < 12 GB ou VRAM ≤ 6 GB), `low` ou `balanced` |
| `SHADOW_LOW_MEMORY` | unset | Defina `1` para forçar o perfil conservador (`low`) |
| `SHADOW_COMFYUI_RESERVE_VRAM` | `0.5` (no `low`) | VRAM (GB) reservada ao desktop no ComfyUI (`--reserve-vram`) |
| `SHADOW_COMFYUI_DISABLE_PINNED_MEMORY` | `1` (no `low`) | Passa `--disable-pinned-memory` para evitar travar ~3 GB de RAM fora do swap |
| `SHADOW_COMFYUI_FP16_UNET` | `0` | Opt-in: passa `--fp16-unet` ao ComfyUI (reduz UNet pela metade; teste visualmente) |
| `SHADOW_GENERATION_TIMEOUT_SECONDS` | `360` | Tempo máximo por imagem antes de interromper |
| `SHADOW_GENERATION_STALL_TIMEOUT_SECONDS` | `180` | Watchdog: interrompe se não houver progresso/mudança de estágio por X segundos |
| `SHADOW_ENGINE_POLL_INTERVAL_SECONDS` | `0.5` | Intervalo de consulta a `/api/history` |
| `SHADOW_ENGINE_MONITOR_INTERVAL_SECONDS` | `5` | Intervalo do monitor de saúde em idle |
| `SHADOW_ENGINE_MONITOR_BUSY_INTERVAL_SECONDS` | `10` | Intervalo do monitor de saúde durante geração ativa |
| `SHADOW_ENGINE_HEALTH_TIMEOUT_SECONDS` | `8` | Timeout das chamadas de saúde (evita falsos offline sob carga) |
| `SHADOW_ENGINE_OFFLINE_THRESHOLD` | `3` | Falhas consecutivas necessárias para marcar o ComfyUI como offline |
| `SHADOW_ENGINE_BUSY_GRACE_SECONDS` | `25` | Período de carência após iniciar geração antes de reportar offline |
| `SHADOW_FREE_MEMORY_AFTER_HEAVY_JOB` | `true` | Chama `/api/free` (sem descarregar modelos) após jobs pesados no perfil `low` |
| `SHADOW_THUMBNAIL_SIZE` | `512` | Lado máximo da miniatura WebP |
| `SHADOW_THUMBNAIL_QUALITY` | `82` | Qualidade WebP da miniatura |
| `SHADOW_CORS_ORIGINS` | `["http://127.0.0.1:5173","http://localhost:5173"]` | Lista JSON de origens permitidas para dev |

Os scripts `start.sh`, `dev.sh` e `start_engine.sh` respeitam as variáveis exportadas no shell, como `SHADOW_PORT`, `SHADOW_HOST`, `SHADOW_COMFYUI_PORT` e `SHADOW_COMFYUI_URL`. Se você alterar a porta do ComfyUI, ajuste também `SHADOW_COMFYUI_URL` para o backend encontrá-lo. Se alterar a porta do backend, use a mesma em `SHADOW_PORT` (o backend e o script leem a mesma variável) e em `SHADOW_CORS_ORIGINS` no modo dev.

## 5. Operação

```bash
./scripts/start.sh     # inicia ComfyUI e backend em segundo plano (logs/PIDs em .run/)
./scripts/stop.sh      # encerra os processos iniciados pelo start.sh
./scripts/dev.sh       # ComfyUI + uvicorn --reload (8000) + Vite (5173)
./scripts/run_tests.sh # ruff + pytest + typecheck + vitest
```

O `start.sh` aguarda o ComfyUI responder em `/api/system_stats` e o backend em `/api/health`. O `stop.sh` envia `SIGTERM` e, se necessário, `SIGKILL` após 10 segundos.

- Aplicação: `http://127.0.0.1:8000/`
- API interativa (Swagger): `http://127.0.0.1:8000/api/docs`
- ComfyUI: `http://127.0.0.1:8188/`

O backend escuta apenas em `127.0.0.1` por padrão e não tem autenticação. Não exponha a porta diretamente à internet ou a redes não confiáveis.

## 6. Desempenho, perfil 6 GB VRAM / 8 GB RAM e recomendações de host

### Perfil conservador (`low`) e tempos esperados (≤ 1 minuto)

Em hosts com `< 12 GB` de RAM ou `≤ 6 GB` de VRAM, `./scripts/start.sh` e o backend ativam automaticamente o perfil **`low`**:

- **Rápida** (`512×512`, 20 passos, sem Hires): **~15–25 s** — ideal para iterar prompts e seeds.
- **Padrão** (`512×512`, 20 + 12 passos, Hires 1,5× → `768×768`): **~40–55 s** — alta nitidez em menos de 1 minuto.
- **Padrão Retrato** (`512×768`, 20 + 12 passos, Hires 1,5× → `768×1152`): **~65–90 s** (com `VAEDecodeTiled` automático).
- **Máxima** (Hires 1,5× + upscale 2×, saída até `1536 px` / ~2,36 MP): **~2–3 min** — uso eventual.

Proteções ativas no perfil `low`:
- ComfyUI iniciado com `--reserve-vram 0.5` e `--disable-pinned-memory` (evita prender ~3 GB de RAM fora do swap e impede congelamento do desktop).
- `VAEDecodeTiled` (tile 512, overlap 64) ativado automaticamente acima de 0,8 MP ou quando a RAM disponível cair abaixo de 2 GB.
- Limites combinados: passos base ≤ 35 (padrão 20), passos Hires ≤ 15 (padrão 12), total ≤ 50, CFG ≤ 12 (padrão 7), difusão ≤ 1,4 MP, Hires > 1,5× apenas em bases ≤ 512×512, proibido Hires > 1,5× + upscale.
- Watchdog de tempo máximo (`360 s`) e sem progresso (`180 s`), além de `POST /api/free` após jobs com Hires/upscale.

### Recomendações de sistema operacional (host com 8 GB de RAM)

Para evitar travamentos do desktop ao rodar ComfyUI + navegador em 8 GB de RAM:

1. **Ative zram (4–8 GB)** ou aumente o arquivo de swap para 6–8 GB e ajuste `vm.swappiness=15`:
   ```bash
   sudo apt install -y zram-tools
   # Em /etc/default/zramswap: ALGO=zstd, PERCENT=50 (ou SIZE=4096)
   sudo systemctl restart zramswap
   sudo sysctl -w vm.swappiness=15
   ```
2. **Proteja o desktop contra OOM com `earlyoom`** (encerra o processo pesado antes de congelar a interface):
   ```bash
   sudo apt install -y earlyoom
   sudo systemctl enable --now earlyoom
   ```
3. **Feche abas/apps pesados** (jogos, vídeos 4K, múltiplas abas Electron) durante gerações com Hires/upscale.
4. **Benchmark opcional:** com `./scripts/start.sh` ativo, execute `./scripts/benchmark.sh` (ou `--standard`) para acompanhar tempos por estágio e uso de RAM/swap.

### Medições históricas de referência (GTX 1660 SUPER 6 GB)

Medições reais numa **GTX 1660 SUPER (6 GB)**, Ubuntu 26.04.1, ComfyUI `v0.50.0` e PyTorch `2.10.0+cu130`, com VAE MSE `vae-ft-mse-840000-ema-pruned`, 25 passos base + 15 passos de Hires e `dpmpp_2m` + `karras`, salvo indicação contrária. Os tempos são os totais observados na API (incluem inicialização, troca de modelo/VAE quando ocorre e escrita do arquivo):

| Configuração | Saída | Tempo observado | Pico de VRAM |
| --- | --- | --- | --- |
| DreamShaper 8, 512×768, sem Hires, 25 passos, VAE MSE (`dpmpp_2m_sde`) | 512×768 | ~36 s | ~5,5 GB |
| DreamShaper 8, 512×768, sem Hires, 25 passos, VAE embutido | 512×768 | ~44 s | ~5,7 GB |
| SD 1.5 base, 512×768, sem Hires, 25 passos | 512×768 | ~59 s | ~5,0 GB |
| DreamShaper 8, 512×768, Hires 1,5× (25+15) | 768×1152 | ~102–122 s (a primeira inclui carga do modelo) | ~5,2 GB |
| DreamShaper 8, 512×768, Hires 2× (25+15) | 1024×1536 | ~245 s | ~5,4 GB |
| DreamShaper 8, 512×768, Hires 1,5× + upscale 2× | 1360×2048 | ~245 s (inclui upscale tiled) | ~5,1 GB |
| DreamShaper 8, 512×512, sem Hires, 25 passos | 512×512 | ~24 s | ~4,9 GB |
| Realistic Vision V6.0, 512×768, sem Hires, 25 passos | 512×768 | ~44 s | ~5,1 GB |
| Realistic Vision V6.0, 512×768, Hires 1,5× (25+15) | 768×1152 | ~101 s | ~5,1 GB |

Observações importantes:

- **Sem OOM** nos casos acima; o pico ficou em torno de 5,1–5,6 GB de 6 GB. O Hires 2× cabe na memória, mas fica bem mais lento por causa do custo de atenção em 1024×1536, então o preset **Padrão** (1,5×) é o melhor equilíbrio.
- O **Real-ESRGAN x4plus** gera um intermediário 4× e depois o `ImageScale` reduz para a saída final. Em imagens maiores o ComfyUI ativa o tiling automaticamente, o que adiciona bastante tempo (~2 minutos no caso 768×1152 → 2048 px de altura). **Hires 2×** e **Hires 1,5× + upscale 2×** levaram ~4 min cada um em retrato; combinar os dois (preset **Máxima**) deve ultrapassar esse tempo (não medido nesta rodada).
- O **ComfyUI faz cache de nós** quando o prompt/workflow é idêntico: repetir exatamente a mesma configuração e seed pode retornar em ~1–2 s. Esse valor é cache, não o tempo real de geração.
- O tempo do preset **Padrão** depende muito da resolução base: 512×768 (768×1152 na saída) fica em ~1,5–2 min; para o menor tempo mantenha 512×512 ou use o preset **Rápida**.

Limites aplicados para evitar OOM e resultados ruins em SD 1.5:

- resolução base de até **1.048.576 pixels** (ex.: 1024×1024);
- resolução de difusão após o Hires fix limitada a **1.536 px por lado** e **1.800.000 pixels**;
- saída final após upscale limitada a **2.048 px por lado** e **4.194.304 pixels** (redução proporcional em Lanczos);
- uma geração por vez (um worker), uma GPU, LoRAs limitados a 3 por job.

Para 6 GB, prefira **512×512 / 512×768 / 768×512** com Hires fix 1,5× (preset **Padrão**) em vez de gerar direto em 1024×1024. Se ocorrer falta de memória, desligue o Hires/upscale, reduza a resolução ou use **Rápida**.

## 7. Solução de problemas

### Imagens pretas, vazias ou totalmente cinzentas

Neste ambiente, iniciar o ComfyUI com `--force-fp16` produziu imagens pretas/vazias na GTX 1660. **Não use `--force-fp16`** — os scripts já iniciam sem esse argumento. Teste com 512×512, 20 passos e seed fixa para confirmar o funcionamento.

### Muito lento ou CUDA indisponível

Verifique o PyTorch dentro do ambiente do motor:

```bash
engine/venv/bin/python -c "import torch; print(torch.__version__, torch.version.cuda, torch.cuda.is_available(), torch.cuda.get_device_name(0))"
```

O esperado é algo como `2.10.0+cu130 13.0 True NVIDIA GeForce GTX 1660 SUPER`. Se `cuda.is_available()` for `False`, verifique o driver NVIDIA. Se o PyTorch instalado for uma build `cu128`, reinstale a build `cu130`:

```bash
uv pip install --python engine/venv/bin/python \
  --index-url https://download.pytorch.org/whl/cu130 \
  "torch==2.10.0+cu130" "torchvision==0.25.0+cu130"
```

### Erro de VRAM / “out of memory” na geração

O backend traduz o erro para uma mensagem em português. Reduza a resolução (por exemplo, 512×512 ou 768×768), diminua passos, feche outros programas que usam a GPU (jogos, outros servidores de IA, navegador com vídeos em alta definição) e tente novamente. Certifique-se de que apenas um processo do ComfyUI está usando a GPU.

### Banner “Motor de geração offline”

1. Confirme se o ComfyUI responde: `curl -s http://127.0.0.1:8188/api/system_stats`
2. Veja o log em `.run/comfyui.log` (ou `engine/ComfyUI` no terminal se iniciado manualmente).
3. Verifique se a porta 8188 não está ocupada: `ss -ltnp | grep 8188`
4. Se o ComfyUI estiver em outra porta/URL, exporte `SHADOW_COMFYUI_URL` antes de subir o backend.
5. Clique em **Tentar novamente** no banner ou no botão de atualizar status no cabeçalho; o backend monitora o motor a cada 5 segundos.

### O modelo não aparece ou aparece desabilitado

- Os checkpoints ficam em `engine/ComfyUI/models/checkpoints` (ou em `SHADOW_MODELS_DIR`). VAEs, upscalers e LoRAs ficam nas pastas irmãs `vae/`, `upscale_models/` e `loras/`. Extensões aceitas: `.safetensors`, `.ckpt`, `.pt`, `.pth`.
- A detecção de família é heurística pelo nome do arquivo. Apenas a família `sd15` é executável na v1; nomes com `sdxl`, `xl`, `pony`, `illustrious`, `flux`, `sd3` etc. aparecem desabilitados com o motivo, mesmo que o arquivo exista.
- Use o botão de recarregar modelos no seletor para reescanear a pasta sem reiniciar o backend. Se o arquivo acabou de ser copiado, aguarde a cópia terminar e recarregue. Para modelos recém-baixados, reinicie também o ComfyUI para que ele reconheça os novos arquivos de VAE/upscaler/LoRA.
- Para conferir o catálogo curado e os checksums: `./scripts/download_models.sh --list`.

### Porta 8000 ou 8188 em uso

```bash
sudo ss -ltnp | grep -E ':8000|:8188'
```

Encerre o processo conflitante ou use outras portas:

```bash
export SHADOW_PORT=8010
export SHADOW_COMFYUI_PORT=8190
export SHADOW_COMFYUI_URL="http://127.0.0.1:8190"
./scripts/start.sh
```

No modo dev com outra porta, ajuste também `SHADOW_BACKEND_URL` para o proxy do Vite e `SHADOW_CORS_ORIGINS` se necessário.

### Frontend desatualizado, tela branca ou 404 ao abrir a raiz

O backend serve `frontend/dist` se ele existir; ele não compila o frontend sozinho. Rode:

```bash
cd frontend && npm run build
```

e reinicie o backend (`./scripts/stop.sh && ./scripts/start.sh`) ou recarregue a página com cache limpo. Verifique também o log do backend: se a pasta `frontend/dist` não existir, há uma mensagem explícita no startup.

### Avisos de rotas deprecadas do ComfyUI

O ComfyUI `v0.50.0` registra avisos sobre rotas sem prefixo (`/prompt`, `/system_stats` etc.). Eles são apenas informativos: o backend já usa exclusivamente as rotas prefixadas `/api/...`.

### Geração interrompida após reiniciar o servidor

Ao iniciar, o backend marca gerações que estavam em `running` como `failed` com uma explicação, e reenfileira as que estavam em `queued`. Isso é esperado e evita jobs “fantasma”. Imagens já concluídas de gerações com múltiplas imagens permanecem disponíveis.

### Redefinir dados locais

Pare o backend e remova `data/` (isso apaga banco, imagens e miniaturas de forma irreversível):

```bash
./scripts/stop.sh
rm -rf data/
./scripts/start.sh
```

Os diretórios são recriados vazios. O formulário do navegador é armazenado em `localStorage` na chave `shadowgenerator.composer.v1`; limpe-o nas ferramentas do navegador se desejar voltar aos padrões.

### Limpeza de instalação

- Remover ComfyUI, ambiente do motor e modelos: `rm -rf engine/` (ou apenas `engine/venv` para reinstalar dependências).
- Remover backend/frontend instalados: `rm -rf backend/.venv frontend/node_modules frontend/dist`.
- Nada disso altera o Python global do sistema nem pacotes instalados via apt.
