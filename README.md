# ShadowGenerator

Aplicação web **100% local** para geração de imagens com Inteligência Artificial, feita para rodar no próprio computador sem APIs pagas, assinaturas ou envio de dados para a nuvem. O frontend em português (pt-BR) conversa com um backend FastAPI que orquestra fila, histórico, arquivos e WebSocket, enquanto o **ComfyUI** executa os workflows de **Stable Diffusion 1.5** na GPU.

Depois de instalado, o uso padrão é offline (sem fontes externas, CDNs ou telemetria). Opcionalmente, você pode ativar a **busca web via Tempest-AI** (`SHADOW_TEMPEST_API_KEY` no `.env`) para pesquisar referências visuais de personagens, objetos ou cenários específicos antes de gerar a imagem.

## Recursos

- **Modelos curados com padrão melhor:** DreamShaper 8 (padrão), Realistic Vision V6.0 B1 e o checkpoint base SD 1.5 opcional, com descrição, tamanho, licença e marcação de recomendado no seletor
- **Script de download com catálogo:** `./scripts/download_models.sh` baixa checkpoints, VAE e upscaler com verificação **SHA-256**, retomada de download e opções `--list`, `--only` e `--all`
- **Prompts em inglês para o modelo, interface em pt-BR:** 4 exemplos estruturados em inglês, prompt negativo sugerido em inglês, aviso de janela útil do CLIP (~75 tokens) e construtor de prompt offline (rótulos e opções em pt-BR; o assunto e os detalhes livres devem ser digitados em inglês)
- **Presets de estilo aplicados no servidor:** Automático, Fotografia realista, Fantasia épica, Ilustração digital, Cinematográfico, Anime e Retrato editorial, com sufixo de prompt e termos negativos extras
- **Hires fix (segunda passada latente):** escala 1,2×–2×, denoise ajustável (0,2–0,8) e passos próprios; presets de qualidade **Rápida**, **Padrão** e **Máxima**
- **VAE dedicado e Clip Skip:** `vae-ft-mse-840000-ema-pruned` detectado automaticamente (`auto`), opção de VAE embutido no checkpoint ou escolha manual; Clip Skip de 1 a 4
- **Amostragem configurável:** amostradores `DPM++ 2M`, `DPM++ 2M SDE`, `DPM++ 3M SDE`, `Euler`, `Euler ancestral` e `Heun`; agendadores `Karras`, `Normal`, `Exponential`, `SGM Uniform` e `Simple`
- **Upscale com Real-ESRGAN:** 2× ou 4× com `RealESRGAN_x4plus.pth` e redução final proporcional em Lanczos, respeitando teto de 2048 px / ~4,19 MP
- **LoRAs:** 1 a 3 LoRAs SD 1.5 de `models/loras`, com forças separadas de modelo e CLIP (0–1,5)
- **Progresso em tempo real por WebSocket**, incluindo soma das etapas do Hires fix e da geração base
- **Metadados completos e reprodutibilidade:** modelo, VAE, Clip Skip, amostrador/agendador, estilo, prompts original e final, seed efetiva, dimensões base/difusão/saída, Hires, upscaler e LoRAs — exibidos no Viewer/Lightbox, reaproveitados por **Reutilizar** e embutidos no PNG baixado (`shadowgenerator` + `parameters`)
- **Galeria, histórico, lightbox, fila com um worker, cancelamento, exclusão e recuperação após reinício**
- **Chat criativo local com memória persistente:** sessões de conversa salvas no SQLite, bot determinístico 100% offline que entende comandos em pt-BR (adicionar/remover/trocar detalhes, nova cena, variação, desfazer, `/contexto`, `/ajuda`) e mantém o contexto entre turnos para gerar imagens evolutivas sem repetir o prompt inteiro
- **Catálogo dinâmico:** varredura de checkpoints (SD 1.5 e SDXL), VAEs, upscalers, LoRAs e embeddings; famílias não suportadas aparecem desabilitadas com explicação
- **Busca web visual (Tempest-AI, opcional):** quando configurado `SHADOW_TEMPEST_API_KEY` no `.env`, permite pesquisar na web via [Tempest-AI](https://ai.buscar.app.br/docs) (SearXNG + extração + síntese visual) para descrever assuntos que o modelo local não conhece bem (ex.: `"Goku of Dragon Ball anime"`) antes ou durante a geração

Ainda **não implementados**: inpainting/outpainting, ControlNet, IP-Adapter, tradução automática offline (Argos/LLM), FaceDetailer, remoção de fundo, perfis de identidade e Flux. Veja [MELHORIAS_QUALIDADE_VISUAL.md](MELHORIAS_QUALIDADE_VISUAL.md) e [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md).

## Arquitetura em resumo

```text
Navegador (React + TypeScript + Vite, servido pelo FastAPI em /)
        │  REST /api/*  +  WebSocket /ws
        ▼
Backend FastAPI
  ├─ Fila de gerações (1 worker)  ──► SQLite (gerações, imagens)
  ├─ Estilos e plano de render    ──► backend/app/styles.py + quality.py
  ├─ Armazenamento local          ──► data/images + data/thumbnails
  ├─ Catálogo de assets           ──► models/{checkpoints,vae,upscale_models,loras}
  └─ ComfyClient (HTTP + WS)      ──► ComfyUI 127.0.0.1:8188
                                              │
                                              └─ Workflow SD 1.5 (VAE, CLIP skip,
                                                 LoRAs, Hires fix, upscale)
```

- **Backend:** Python 3.12 em `backend/.venv` (gerenciado por `uv`), FastAPI, Pydantic, SQLAlchemy assíncrono + SQLite (WAL), `httpx`, WebSocket.
- **Frontend:** React 19, TypeScript, Vite, CSS Modules; build estático em `frontend/dist`.
- **Motor:** ComfyUI `v0.50.0` isolado em `engine/venv` (PyTorch `2.10.0+cu130`), sem alterar o Python global do sistema.
- **Modelo padrão:** finetune curado preferido (`DreamShaper_8_pruned.safetensors`), seguido de `Realistic_Vision_V6.0_NV_B1_fp16.safetensors` e de qualquer outro SD 1.5 instalado. O base `v1-5-pruned-emaonly.safetensors` permanece disponível como comparação.

## Requisitos

- Ubuntu 26.04.1 LTS (testado nesse ambiente) com driver NVIDIA funcionando (`nvidia-smi`)
- GPU NVIDIA com 6 GB de VRAM (referência: GTX 1660 SUPER); os limites padrão foram ajustados para essa GPU
- `uv`, Node.js 22 LTS + npm, `git`, `curl` e `sha256sum`
- Acesso à internet apenas durante a instalação (dependências, ComfyUI e modelos). O uso diário não precisa de internet.
- O Python global do sistema (3.14) **não é modificado**: backend e motor usam ambientes próprios com Python 3.12 gerenciado pelo `uv`.

## Instalação rápida

Na raiz do repositório:

```bash
./scripts/setup.sh            # backend (uv sync) + frontend (npm install + build)
./scripts/install_engine.sh   # ComfyUI v0.50.0 + PyTorch cu130 em engine/venv
./scripts/download_models.sh  # DreamShaper 8, Realistic Vision V6.0, VAE MSE e Real-ESRGAN (~4,4 GB)
```

Para incluir também o checkpoint base SD 1.5 (~4 GB) use `./scripts/download_models.sh --all`. Para baixar só itens específicos: `./scripts/download_models.sh --only dreamshaper,vae`. O script valida todos os arquivos com SHA-256 antes de movê-los para a pasta final.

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

## Como usar

1. Descreva a cena **em inglês** (o CLIP do SD 1.5 entende melhor) ou clique em um dos exemplos ou use o **construtor de prompt** (que monta uma estrutura em inglês a partir de campos e opções prontas).
2. Escolha o **modelo** (DreamShaper 8 é o recomendado para uso geral), um **estilo**, a **resolução base** e o preset de **qualidade**:
   - **Rápida:** 20 passos, sem segunda passada (~15–25 s em 512×512);
   - **Padrão:** 20 + 12 passos, Hires fix 1,5× (~40–60 s em 512×512);
   - **Máxima:** Hires fix 1,5× + upscale 2× (~2–3 min; uso eventual em 6 GB).
3. Opcionalmente abra **Configurações avançadas** para prompt negativo, passos, CFG, amostrador, agendador, Clip Skip, VAE, Hires fix detalhado, upscale e LoRAs.
4. Use a quantidade **1–4** para gerar variações com seeds consecutivas a partir da seed base.
5. Clique em **Gerar imagem**. O progresso aparece na área de resultado e pode ser cancelado a qualquer momento.
6. Ao concluir, a imagem aparece em **Sua criação** com metadados completos. Use **Baixar** (PNG com metadados embutidos), **Reutilizar**, **Ver em tela cheia** ou **Excluir**.
7. As imagens ficam na aba **Galeria** e as gerações (inclusive canceladas ou com falha) na aba **Histórico**.

### Chat criativo (memória entre mensagens)

1. Clique em **Chat** no cabeçalho ou no botão **Novo chat** para iniciar uma conversa. O histórico de cada conversa fica no SQLite e sobrevive a reinícios do servidor.
2. Descreva a cena em português (ou inglês): por exemplo, “Um guerreiro medieval com armadura dourada”. O bot traduz o vocabulário visual comum para inglês, compõe o prompt efetivo e envia a geração para a mesma fila do ComfyUI usando as configurações atuais do Estúdio (modelo, estilo, resolução, Hires etc.).
3. Continue pedindo ajustes sem repetir a cena: “adicione um chapéu vermelho”, “remova o chapéu”, “mude o fundo para uma floresta”, “outra versão” ou “nova cena: um gato preto dormindo”. Use `/contexto` para ver o que o bot lembra, `/desfazer` para voltar uma alteração e `/ajuda` para a lista de comandos.
4. Cada resposta do bot mostra o prompt da cena (com botão de copiar) e o cartão da geração com progresso em tempo real, cancelamento e miniaturas clicáveis para abrir no visualizador. As imagens também aparecem na Galeria.
5. Use **Ajustar no Estúdio** para levar o prompt atual ao formulário e ajustar parâmetros, ou **Novo chat** no cabeçalho/sidebar para começar uma sessão isolada. Excluir uma conversa remove apenas o histórico do chat; imagens e gerações permanecem.
6. Se o ComfyUI estiver offline, o bot continua respondendo e guardando o contexto; a tentativa de geração é registrada com um aviso na resposta.

### Limites e padrões (perfil conservador 6 GB VRAM / 8 GB RAM — detectado automaticamente)

Em máquinas com `< 12 GB` de RAM ou `≤ 6 GB` de VRAM (ou com `SHADOW_LOW_MEMORY=1`), o backend e o frontend ativam automaticamente o **perfil `low`** (saída de alta qualidade em ≤ 1 min sem congelar o desktop), com `VAEDecodeTiled`, estimativa de tempo/memória antes de gerar e watchdog contra travamentos:

| Parâmetro | Limite / padrão (perfil `low`) |
| --- | --- |
| Prompt / prompt negativo | 1–2.000 / 0–2.000 caracteres (termos e sufixos de estilo duplicados são limpos) |
| Dimensões base | 256–1.536 px, múltiplas de 8, máximo de 1.048.576 pixels (ex.: 1024×1024) |
| Difusão após Hires fix | lado máximo 1.536 px e máximo de **1,4 MP** (Hires > 1,5× apenas em bases ≤ 512×512) |
| Saída final após upscale | lado máximo **1.536 px** e **~2,36 MP** (ex.: 1536×1536 ou 1024×1536); não combina Hires > 1,5× com upscale |
| Imagens por geração | 1–4 sem Hires; máx. **2** com Hires; máx. **1** com upscale |
| Seed | `-1` (aleatória) ou 0–4.294.967.295 |
| Passos / passos do Hires | 1–35 (padrão **20**) / 1–15 (padrão **12**); orçamento combinado máx. **50** (aviso > 45) |
| CFG | 1–12 (padrão **7**; aviso acima de 9) |
| Hires fix | escala 1,2–2,0 (padrão 1,5), denoise 0,2–0,8 (padrão 0,45), desligado por padrão na API |
| Upscale | fator `0`, `2` ou `4`; modelo de `models/upscale_models` |
| VAE | `auto` (dedicado instalado ou embutido), `embedded` ou arquivo de `models/vae`; **`VAEDecodeTiled`** automático > 0,8 MP ou RAM livre < 2 GB |
| Clip Skip | 1–4 (padrão 1) |
| LoRAs | 0–3 por geração; forças de modelo e CLIP entre 0 e 1,5 (padrão 0,8); nomes únicos |
| Amostradores | `dpmpp_2m` (padrão), `dpmpp_2m_sde`, `dpmpp_3m_sde`, `euler`, `euler_ancestral`, `heun` |
| Agendadores | `karras` (padrão), `normal`, `exponential`, `sgm_uniform`, `simple` |
| Estilos | `none`, `realistic`, `fantasy`, `digital_art`, `cinematic`, `anime`, `editorial` |
| Modelos suportados | família `sd15` (outras famílias aparecem desabilitadas com explicação) |
| Modos | `txt2img` |

> Para hardware com ≥ 16 GB de RAM e > 6 GB de VRAM, defina `SHADOW_MEMORY_PROFILE=balanced` no `.env`. No frontend, o Hires fix vem ligado por padrão (preset **Padrão** em 512×512 → 768×768 em ~45 s). Na API, ele é opcional (`hires_fix: false` por padrão).

## Testes

```bash
./scripts/run_tests.sh
```

O script executa:

- Backend: `uv run ruff check app tests` e `uv run pytest -q` (testes usam um motor falso; não precisam de GPU nem do ComfyUI)
- Frontend: `npm run typecheck` e `npm run test` (Vitest em ambiente Node para utilitários, plano de renderização, validação, metadados, reducer e helpers do chat)

## Estrutura do repositório

```text
backend/                 API FastAPI, fila, motor ComfyUI, armazenamento e testes
  app/
    api/                 Rotas REST (incluindo chat) e WebSocket
    engine/              Contrato Engine, cliente ComfyUI e workflows versionados
    services/            Fila, eventos, catálogo de assets, storage e chat_bot local
    quality.py           Plano de renderização (Hires/upscale/limites)
    styles.py            Presets de estilo (sufixo de prompt e negativo)
    constants.py         Limites e padrões compartilhados
  tests/
frontend/                React + TypeScript + Vite servido pelo backend
  src/
    components/          Header, Composer, Viewer, Chat, Gallery, Lightbox, Toasts...
    hooks/               useStudio + reducer, useChat, useSocket, useToasts
    lib/                 Limites, validação, form, chat, metadados, formatação e API
scripts/                 setup, instalação do motor, download de modelos, execução, testes
docs/                    Arquitetura, API e instalação
data/                    Banco SQLite e imagens do usuário (ignorado pelo git)
engine/                  ComfyUI, venv e modelos (ignorado pelo git)
```

## Documentação

- [docs/INSTALLATION.md](docs/INSTALLATION.md) — instalação detalhada, catálogo de modelos, variáveis de ambiente, desempenho e solução de problemas
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — arquitetura interna, fluxo de geração e guia de extensão
- [docs/API.md](docs/API.md) — referência REST, WebSocket, limites e exemplos com `curl`
- [MELHORIAS_QUALIDADE_VISUAL.md](MELHORIAS_QUALIDADE_VISUAL.md) — plano de melhorias de qualidade visual (nitidez HD/1080p+ em ≤ 1 min)
- [PLAN.md](PLAN.md) — requisitos originais do projeto

## Privacidade e licenças

- Prompts, imagens, banco e configurações permanecem somente neste computador (`data/` e `localStorage` do navegador).
- O servidor escuta apenas em `127.0.0.1` por padrão e não possui autenticação; não o exponha diretamente à rede sem proteção adicional.
- **ComfyUI** é software livre (licença GPL-3.0). Os checkpoints SD 1.5 e o VAE usados pelo script (DreamShaper 8, Realistic Vision V6.0 B1, Stable Diffusion 1.5 base e VAE MSE 840000) são distribuídos sob **CreativeML OpenRAIL-M**; consulte os termos de cada modelo antes de usar imagens comercialmente.
- **Real-ESRGAN** (`RealESRGAN_x4plus.pth`) é distribuído sob licença BSD-3-Clause. Verifique a licença de qualquer LoRA ou upscaler adicional que você instalar.
