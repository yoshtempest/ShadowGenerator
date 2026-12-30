# ShadowGenerator

Aplicação web **100% local** para geração de imagens com Inteligência Artificial, feita para rodar no próprio computador sem APIs pagas, assinaturas ou envio de dados para a nuvem. O frontend em português (pt-BR) conversa com um backend FastAPI que orquestra fila, histórico, arquivos e WebSocket, enquanto o **ComfyUI** executa os workflows de **Stable Diffusion 1.5** na GPU.

Depois de instalado, o uso é totalmente offline: não há fontes, CDNs, telemetria ou chamadas externas.

## Recursos da versão 1

- Prompt positivo e prompt negativo (até 2.000 caracteres cada)
- Resoluções predefinidas (quadrado, retrato, paisagem e variações HD) e resolução personalizada
- 1 a 4 imagens por geração, com seed aleatória (`-1`) ou fixa (reprodutível)
- Passos (1–60), CFG (1–20), seleção de modelo e amostragem padrão `DPM++ 2M · Karras`
- Configurações avançadas em seção recolhível; escolhas do formulário salvas no navegador
- Progresso em tempo real por WebSocket (etapa, imagem atual, porcentagem, tempo)
- Visualizador principal com metadados, download do arquivo original e **Reutilizar parâmetros**
- Galeria em grade + histórico de gerações, paginação, exclusão com confirmação e lightbox com navegação por teclado
- Fila com um único worker (uma GPU), cancelamento de gerações na fila ou em andamento e recuperação após reinício do servidor
- Catálogo de modelos por leitura de pastas, com detecção de família e bloqueio explícito de famílias ainda não suportadas
- Miniaturas WebP leves preservando o arquivo original em PNG/JPEG/WEBP
- Estados de motor offline/online, reconexão automática do WebSocket e avisos em português

Recursos como img2img, inpainting/outpainting, ControlNet, IP-Adapter, LoRAs, upscaling, remoção de fundo, biblioteca de modelos com download, gerenciamento de workflows e preservação de identidade de personagem **não estão implementados nesta versão**, mas a arquitetura foi preparada para recebê-los — veja [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Arquitetura em resumo

```text
Navegador (React + TypeScript + Vite, servido pelo FastAPI em /)
        │  REST /api/*  +  WebSocket /ws
        ▼
Backend FastAPI
  ├─ Fila de gerações (1 worker)  ──► SQLite (gerações, imagens)
  ├─ Armazenamento local          ──► data/images + data/thumbnails
  ├─ Catálogo de checkpoints      ──► engine/ComfyUI/models/checkpoints
  └─ ComfyClient (HTTP + WS)      ──► ComfyUI 127.0.0.1:8188
                                              │
                                              └─ Stable Diffusion 1.5 (GPU NVIDIA)
```

- **Backend:** Python 3.12 em `backend/.venv` (gerenciado por `uv`), FastAPI, Pydantic, SQLAlchemy assíncrono + SQLite (WAL), `httpx`, WebSocket.
- **Frontend:** React 19, TypeScript, Vite, CSS Modules; build estático em `frontend/dist`.
- **Motor:** ComfyUI `v0.50.0` isolado em `engine/venv` (PyTorch `2.10.0+cu130`), sem alterar o Python global do sistema.
- **Modelo inicial:** `v1-5-pruned-emaonly.safetensors` (Stable Diffusion 1.5, licença CreativeML OpenRAIL-M).

## Requisitos

- Ubuntu 26.04.1 LTS (testado nesse ambiente) com driver NVIDIA funcionando (`nvidia-smi`)
- GPU NVIDIA com 6 GB de VRAM (referência: GTX 1660 SUPER); o modelo padrão e os limites foram ajustados para ~6 GB
- `uv`, Node.js 22 LTS + npm, `git`, `curl` e `sha256sum`
- Acesso à internet apenas durante a instalação (dependências, ComfyUI e checkpoint). O uso diário não precisa de internet.
- O Python global do sistema (3.14) **não é modificado**: backend e motor usam ambientes próprios com Python 3.12 gerenciado pelo `uv`.

## Instalação rápida

Na raiz do repositório:

```bash
./scripts/setup.sh            # backend (uv sync) + frontend (npm install + build)
./scripts/install_engine.sh   # ComfyUI v0.50.0 + PyTorch cu130 em engine/venv
./scripts/download_model.sh   # checkpoint SD 1.5 (~4 GB) com verificação SHA-256
```

O passo a passo detalhado, incluindo instalação manual equivalente e solução de problemas, está em [docs/INSTALLATION.md](docs/INSTALLATION.md).

> **Importante para a GTX 1660:** use PyTorch **cu130** e **não** inicie o ComfyUI com `--force-fp16`. Neste ambiente, `cu128` foi muito mais lento e `--force-fp16` produziu imagens pretas/vazias; a precisão padrão gera imagens corretas.

## Execução

### Uso normal (produção local)

```bash
./scripts/start.sh    # sobe ComfyUI (8188) e o backend/frontend (8000) em segundo plano
./scripts/stop.sh     # encerra os dois processos
```

Acesse **http://127.0.0.1:8000/**. A documentação interativa da API fica em **http://127.0.0.1:8000/api/docs**.

Os logs e PIDs ficam em `.run/` (`comfyui.log`, `backend.log`, etc.). Se o frontend ainda não estiver compilado, `start.sh` executa `npm run build` antes de subir o backend.

### Desenvolvimento

```bash
./scripts/dev.sh      # ComfyUI + backend com reload (8000) + Vite (5173)
```

O Vite faz proxy de `/api` e `/ws` para o backend. Acesse **http://127.0.0.1:5173/**.

### Execução manual (opcional)

```bash
# Terminal 1 — ComfyUI (sem --force-fp16)
./scripts/start_engine.sh

# Terminal 2 — backend servindo o frontend compilado
cd backend && ./.venv/bin/python -m app
```

## Como usar

1. Escreva o prompt (por exemplo, *“Crie um guerreiro medieval utilizando uma armadura dourada, segurando uma espada flamejante, em um cenário sombrio.”*) ou clique em um exemplo.
2. Escolha o modelo, a resolução e, se quiser, abra **Configurações avançadas** para prompt negativo, passos, CFG e seed.
3. Clique em **Gerar imagem**. O progresso aparece na área de resultado e pode ser cancelado a qualquer momento.
4. Ao concluir, a imagem aparece em **Sua criação** com metadados. Use **Baixar**, **Reutilizar parâmetros**, **Ver em tela cheia** ou **Excluir**.
5. As imagens ficam na aba **Galeria** e as gerações (inclusive canceladas ou com falha) na aba **Histórico**. Clique em qualquer miniatura para selecionar/ver.

### Limites da versão 1 (espelhados no frontend e no backend)

| Parâmetro | Limite / padrão |
| --- | --- |
| Prompt / prompt negativo | 1–2.000 caracteres / 0–2.000 |
| Dimensões | 256–1.536 px, múltiplas de 8, máximo de 1.048.576 pixels (ex.: 1024×1024) |
| Imagens por geração | 1–4 (padrão 1) |
| Seed | `-1` (aleatória) ou 0–4.294.967.295 |
| Passos | 1–60 (padrão 25) |
| CFG | 1–20 (padrão 7) |
| Modelos suportados | família `sd15` (outras famílias aparecem desabilitadas com explicação) |
| Modos | `txt2img` |

Recomendação para 6 GB de VRAM: comece com **512×512** ou **768×768** e 20–25 passos; 1024×1024 funciona, porém é bem mais lento e mais próximo do limite de memória.

## Testes

```bash
./scripts/run_tests.sh
```

O script executa:

- Backend: `uv run ruff check app tests` e `uv run pytest -q` (testes usam um motor falso; não precisam de GPU nem do ComfyUI)
- Frontend: `npm run typecheck` e `npm run test` (Vitest em ambiente Node para utilitários e reducer)

## Estrutura do repositório

```text
backend/                 API FastAPI, fila, motor ComfyUI, armazenamento e testes
  app/
    api/                 Rotas REST e WebSocket
    engine/              Contrato Engine, cliente ComfyUI e registro de workflows
    services/            Fila, eventos, catálogo de modelos, storage
  tests/
frontend/                React + TypeScript + Vite servido pelo backend
  src/
    components/          Header, Composer, Viewer, Gallery, Lightbox, Toasts...
    hooks/               useStudio + reducer, useSocket, useToasts
    lib/                 Limites, validação, API, formatação e persistência do form
scripts/                 setup, instalação do motor, modelo, execução, testes
docs/                    Arquitetura, API e instalação
data/                    Banco SQLite e imagens do usuário (ignorado pelo git)
engine/                  ComfyUI, venv e checkpoints (ignorado pelo git)
```

## Documentação

- [docs/INSTALLATION.md](docs/INSTALLATION.md) — instalação detalhada, variáveis de ambiente, desempenho e solução de problemas
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — arquitetura interna e guia de extensão para os próximos recursos
- [docs/API.md](docs/API.md) — referência REST, WebSocket, limites e exemplos com `curl`
- [PLAN.md](PLAN.md) — requisitos originais do projeto

## Privacidade e licenças

- Prompts, imagens, banco e configurações permanecem somente neste computador (`data/` e `localStorage` do navegador).
- O servidor escuta apenas em `127.0.0.1` por padrão e não possui autenticação; não o exponha diretamente à rede sem proteção adicional.
- **ComfyUI** é software livre (licença GPL-3.0). **Stable Diffusion 1.5** é distribuído sob a licença CreativeML OpenRAIL-M; consulte os termos antes de usar imagens comercialmente.
