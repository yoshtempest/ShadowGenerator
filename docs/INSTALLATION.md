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
| Modelo | `engine/ComfyUI/models/checkpoints/v1-5-pruned-emaonly.safetensors` | Stable Diffusion 1.5, ~4,0 GB, SHA-256 verificado |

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
./scripts/download_model.sh
```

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

### O que `download_model.sh` faz

Baixa o checkpoint Stable Diffusion 1.5 para `engine/ComfyUI/models/checkpoints/v1-5-pruned-emaonly.safetensors` (ou para `SHADOW_MODELS_DIR`, se definido):

- URL: `https://huggingface.co/stable-diffusion-v1-5/stable-diffusion-v1-5/resolve/main/v1-5-pruned-emaonly.safetensors`
- SHA-256 esperado: `6ce0161689b3853acaa03779ec93eafe75a02f4ced659bee03f50797806fa2fa`
- Tamanho: ~4,0 GB
- Licença: CreativeML OpenRAIL-M

O download usa retomada (`curl -C -`) e só renomeia o arquivo final depois de conferir o SHA-256.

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

# --- modelo
mkdir -p engine/ComfyUI/models/checkpoints
curl -L --fail -C - -o engine/ComfyUI/models/checkpoints/v1-5-pruned-emaonly.safetensors \
  https://huggingface.co/stable-diffusion-v1-5/stable-diffusion-v1-5/resolve/main/v1-5-pruned-emaonly.safetensors
sha256sum engine/ComfyUI/models/checkpoints/v1-5-pruned-emaonly.safetensors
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
| `SHADOW_MODELS_DIR` | `<COMFYUI_DIR>/models/checkpoints` | Pasta de checkpoints escaneada |
| `SHADOW_DEFAULT_MODEL` | automático | Nome do checkpoint padrão (precisa estar na pasta) |
| `SHADOW_DEFAULT_SAMPLER` | `dpmpp_2m` | Amostrador padrão dos workflows |
| `SHADOW_DEFAULT_SCHEDULER` | `karras` | Agendador padrão |
| `SHADOW_GENERATION_TIMEOUT_SECONDS` | `600` | Tempo máximo por imagem antes de interromper |
| `SHADOW_ENGINE_POLL_INTERVAL_SECONDS` | `0.4` | Intervalo de consulta a `/api/history` |
| `SHADOW_ENGINE_MONITOR_INTERVAL_SECONDS` | `5` | Intervalo do monitor de saúde do motor |
| `SHADOW_ENGINE_HEALTH_TIMEOUT_SECONDS` | `2` | Timeout das chamadas de saúde |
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

## 6. Desempenho esperado e limites para 6 GB de VRAM

Medições de referência em uma GTX 1660 SUPER com 6 GB, 512×512, 20 passos, seed fixa:

- **Primeira geração (modelo frio):** ~47 s (inclui carregamento do checkpoint na GPU)
- **Gerações seguintes (modelo quente):** ~17 s por imagem
- **Etapas por segundo:** o progresso chega via WebSocket do ComfyUI e é publicado quase em tempo real

O limite de resolução do app é de **1.048.576 pixels** (por exemplo, 1024×1024) com no máximo 4 imagens por job. Resoluções maiores e mais passos aumentam bastante o tempo e o risco de falta de memória de vídeo. Para 1024×1024, prefira 15–25 passos e não execute outras aplicações pesadas de GPU ao mesmo tempo. O backend processa apenas uma geração por vez (fila com um worker), o que evita concorrência excessiva na VRAM.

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

- Os checkpoints ficam em `engine/ComfyUI/models/checkpoints` (ou em `SHADOW_MODELS_DIR`). Extensões aceitas: `.safetensors`, `.ckpt`, `.pt`, `.pth`.
- A detecção de família é heurística pelo nome do arquivo. Apenas a família `sd15` é executável na v1; nomes com `sdxl`, `xl`, `pony`, `illustrious`, `flux`, `sd3` etc. aparecem desabilitados com o motivo, mesmo que o arquivo exista.
- Use o botão de recarregar modelos no seletor para reescanear a pasta sem reiniciar o backend. Se o arquivo acabou de ser copiado, aguarde a cópia terminar e recarregue.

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
