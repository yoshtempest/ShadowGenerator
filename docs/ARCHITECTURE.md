# Arquitetura e guia de extensão

O ShadowGenerator separa claramente **interface**, **orquestração** e **execução**: o FastAPI cuida da fila, persistência, arquivos, API e WebSocket; o ComfyUI executa os grafos de difusão. Não há motor de difusão próprio — o ComfyUI é a única peça que fala com a GPU, o que mantém a aplicação leve e preparada para novos workflows.

## Visão geral

```text
┌────────────────────────────── Navegador ──────────────────────────────┐
│ React 19 + TypeScript + Vite                                          │
│  App → useStudio (useReducer) ⇄ useSocket (WS + reconexão)            │
│       → useChat (sessões persistentes + bot local)                    │
│  Composer | Viewer | Gallery/Histórico | Chat | Lightbox | Confirm    │
│  localStorage: shadowgenerator.composer.v1                            │
└───────────────┬───────────────────────────────┬───────────────────────┘
                │ REST /api/* (fetch)           │ WS /ws (eventos)
                ▼                               ▼
┌────────────────────────────── FastAPI ───────────────────────────────┐
│ routes_system routes_generations routes_images routes_chat ws          │
│ AppState: Settings, Database, EventBus, ModelCatalog, ImageStorage,   │
│           ComfyEngine, GenerationQueue                                │
│                                                                       │
│ GenerationQueue (worker único)                                        │
│   pending deque → _current_job_id → mark running → ComfyEngine.generate│
│   progress/estado → SQLite + EventBus → WebSocket                     │
└───────────────┬───────────────────────────────┬───────────────────────┘
                │ HTTP + WS (/api/...)          │ arquivos atômicos
                ▼                               ▼
┌──────────── ComfyUI v0.50.0 ───────────┐   data/images + data/thumbnails
│ CheckpointLoader → CLIP skip → LoRAs   │   data/shadow.db (SQLite WAL)
│ CLIPTextEncode x2 → KSampler → Hires   │
│ (LatentUpscale+KSampler) → VAE →       │
│ upscale opcional → SaveImage ("7")     │
└────────────────────────────────────────┘
```

## Estrutura do backend

```text
backend/app/
  main.py              create_app, tratamento de erros, CORS, static mount
  config.py            Settings (prefixo SHADOW_), caminhos derivados
  constants.py         limites, amostradores, agendadores e padrões compartilhados
  database.py          engine async SQLAlchemy + pragmas SQLite (WAL)
  db_models.py         Generation, Image, Conversation, ChatMessage, UTCDateTime
  domain.py            GenerationStatus, ModelFamily
  quality.py           RenderPlan, Hires/upscale e limites de difusão/saída
  styles.py            presets de estilo (sufixo de prompt e negativo extra)
  schemas.py           GenerationRequest/Out, ImageOut, ModelListOut, Health...
  exceptions.py        hierarquia ShadowError e mapeamento para HTTP
  state.py             AppState (container de dependências e ciclo de vida)
  api/
    routes_system.py   GET /api/health, GET /api/models
    routes_generations.py POST/GET/cancel/DELETE gerações
    routes_images.py   listagem, arquivo, thumbnail, download, DELETE
    routes_chat.py     conversas persistentes, mensagens e turnos do bot local
    ws.py              /ws (eventos + heartbeat + hello)
  engine/
    base.py            contrato Engine, EngineHealth, GenerationSpec, ImageResult
    comfy_client.py    cliente HTTP/WS de baixo nível para o ComfyUI
    comfy_engine.py    implementação de Engine, timeout, cancelamento, erros
    workflows/
      registry.py      WorkflowRegistry: (modo, família) → WorkflowTemplate
      sd15_txt2img.py  grafo SD 1.5: nós base 1–7 + extras 8–17 (VAE, VAEDecodeTiled,
                       CLIP skip, LoRAs, Hires fix, upscale); WORKFLOW_VERSION = sd15_txt2img@3
  services/
    events.py          EventBus em memória (fan-out por assinante)
    chat_bot.py        bot local determinístico: contexto, comandos pt-BR/inglês e tradução visual
    models.py          ModelCatalog: checkpoints, VAEs, upscalers, LoRAs, curadoria
    generation_queue.py fila, worker, estilos, plano de render, metadata, monitor
    storage.py         ImageStorage: gravação atômica, PNG com metadata, thumbnails
backend/tests/         testes isolados com FakeEngine (sem GPU/ComfyUI)
```

### Fluxo de uma geração (`POST /api/generations`)

1. `routes_generations.create_generation` consulta a saúde do ComfyUI; se offline retorna `503`.
2. `ModelCatalog.resolve` valida o modelo pedido (ou escolhe o padrão curado), rejeita modelos ausentes (`422`), desconhecidos (`422`) e famílias não suportadas (`422`); se não houver nenhum checkpoint, retorna `503` com instrução de download.
3. `GenerationQueue.enqueue` aplica o preset de estilo (`compose_prompt`/`compose_negative_prompt`), resolve `vae`/`upscaler`/`loras` no `ModelCatalog` (erros viram `422`), calcula o `RenderPlan` (Hires + upscale limitado) e persiste em `Generation.params` o texto original, estilo, parâmetros de qualidade, VAE/upscaler resolvidos, LoRAs e `render_plan`. A geração nasce `queued` com `total_steps = count × (steps + hires_steps se hires_fix)`.
4. O worker único (`_process`) marca `running` e publica `generation.updated`. Para cada `position` em `0..count-1`, calcula a seed efetiva `(base_seed + position) % 2**32` (se a seed base for `-1`, sorteia uma vez com `secrets.randbelow`), monta um `GenerationSpec` com todas as opções de qualidade e chama `ComfyEngine.generate`.
5. `ComfyEngine.generate` resolve o template em `workflow_registry.resolve(mode, family)`, monta o grafo, envia para `POST /api/prompt`, acompanha o progresso pelo WebSocket de eventos do ComfyUI (com fallback de polling em `/api/history/{prompt_id}`) e baixa a imagem via `/api/view`.
6. O callback `on_progress` converte o progresso por nó (`_combined_progress`) em passos acumulados (primeira passada + Hires), persiste porcentagem/etapa/imagem atual no SQLite e publica `generation.progress`. O total considera todas as imagens do job.
7. Ao receber a imagem, `ImageStorage.save` valida o arquivo, grava o PNG com metadados (`shadowgenerator` JSON + `parameters` em chunks comprimidos), preserva JPEG/WEBP como estão e gera uma miniatura WebP com fundo escuro achatado (suporta transparência). A linha `Image` é criada, o arquivo é gravado de forma atômica (`tmp` + `os.replace`) e o backend publica `generation.updated` e `image.created`.
8. Ao terminar todas as imagens, a geração passa a `completed`, `progress = 100`, `completed_at` é preenchido, `session.commit()` persiste e `generation.updated` é publicado.
9. Erros do ComfyUI são traduzidos para mensagens acionáveis em português (`humanize_comfy_error`), incluindo falta de VRAM, checkpoint/VAE/upscaler ausente e módulo ausente. O status vira `failed` com o texto em `error`.

### Máquina de estados e cancelamento

```text
queued ──► running ──► completed
  │           ├──────► failed
  │           └──────► cancelled
  └──────────────────► cancelled
```

- Apenas `queued`/`running` são estados ativos (`ACTIVE_STATUSES`).
- **Cancelar na fila:** remove o ID da deque, marca `cancelled` e publica `generation.updated` imediatamente; a resposta já contém `cancelled`.
- **Cancelar em execução:** sinaliza `cancel_event` do job e chama `POST /api/interrupt` no ComfyUI. A resposta HTTP devolve o snapshot ainda `running`; a transição terminal `cancelled` chega de forma assíncrona por `generation.updated` quando o worker encerra. O frontend trata respostas HTTP atrasadas para não reativar um job já terminal.
- **Excluir geração ativa:** bloqueado com `409`; é preciso cancelar e aguardar o término.
- **Excluir imagem de geração ativa:** bloqueado com `409`.
- **Excluir imagem de geração com várias imagens:** remove só a imagem, mantém a geração e publica `image.deleted` seguido de `generation.updated`.
- **Excluir a última imagem de uma geração:** remove a imagem e a geração, publica `image.deleted` e `generation.deleted` com o mesmo `image_ids`.
- **Recuperação no startup:** gerações `running` órfãs viram `failed` com explicação; gerações `queued` são reenfileiradas. No desligamento gracioso, jobs em execução são marcados como `failed`.

### Chat criativo e memória entre turnos

1. `POST /api/chat/conversations` cria uma sessão vazia com título padrão `Novo chat`; o título é derivado da primeira mensagem quando não informado.
2. `POST /api/chat/conversations/{id}/messages` carrega a conversa com mensagens e gerações vinculadas, chama `process_chat_message` (100% local, sem rede) com o `Conversation.state` atual e persiste as mensagens `user` e `assistant` na mesma transação. Cada mensagem do bot guarda o prompt efetivo em `meta.effective_prompt`; a cena evolui de forma cumulativa (adicionar/remover/trocar detalhes, nova cena, variação, desfazer).
3. Quando o bot decide gerar (`should_generate`), a rota monta um `GenerationRequest` com o prompt efetivo + opções enviadas pelo frontend, valida com `ModelCatalog.resolve` e `validate_profile_constraints` (perfil `low`/`balanced`) e enfileira via `GenerationQueue.enqueue`. O `Generation` resultante é vinculado à mensagem (`generation_id`), reutilizando fila, eventos WebSocket, armazenamento e galeria existentes.
4. Se o ComfyUI estiver offline ou houver erro de enfileiramento, as mensagens e o contexto já persistidos são mantidos e a resposta do bot recebe uma nota de erro (`meta.generation_error`), sem perder o histórico. Ao excluir a conversa, apenas `chat_conversations`/`chat_messages` são removidas; as gerações e imagens continuam disponíveis.

### Persistência

SQLite em `data/shadow.db`, modo WAL, `foreign_keys=ON`, `busy_timeout=5000`, `synchronous=NORMAL`. Datetimes são armazenados em UTC sem timezone e devolvidos cientes de UTC (`UTCDateTime`).

**`generations`**: `id` (UUID), `status`, `mode`, `prompt` (texto final com estilo), `negative_prompt` (final), `model`, `width`, `height`, `count`, `seed` (seed base pedida; `-1` = aleatória), `steps`, `cfg`, `sampler`, `scheduler`, `progress`, `current_step`, `total_steps`, `current_image`, `error`, `params` (JSON), `created_at`, `started_at`, `completed_at`. O JSON `params` guarda `style`, `original_prompt`, `original_negative_prompt`, `clip_skip`, `vae` resolvido, parâmetros de Hires/upscale, `upscaler` resolvido, `loras` e `render_plan` (base, difusão e saída). Não foi necessária migração de esquema.

**`images`**: `id` (UUID), `generation_id` (FK CASCADE), `position`, `filename`, `thumbnail_filename`, `width`, `height` (finais), `file_size`, `seed` (seed efetiva da imagem), `meta` (JSON com `prompt_id`, nome original no ComfyUI, `workflow_version`, VAE, Clip Skip, LoRAs, Hires e upscale), `created_at`. `ImageOut`/`GenerationOut` derivam o plano de renderização de `Generation.params` com fallback para gerações antigas.

**`chat_conversations`**: `id` (UUID), `title`, `preview`, `message_count`, `state` (JSON com `current_prompt`, `previous_prompts`, `turn_count`, `last_intent`, `last_user_message`), `created_at`, `updated_at`. **`chat_messages`**: `id` (UUID), `conversation_id` (FK CASCADE), `role` (`user`/`assistant`), `content`, `position`, `generation_id` (FK `SET NULL`), `meta` (JSON com `intent`, `effective_prompt`, `context_used`, `prompt` e eventual `generation_error`), `created_at`. As tabelas são aditivas (criadas por `Base.metadata.create_all`) e não apagam gerações ou imagens quando uma conversa é excluída.

As imagens são ordenadas por `created_at DESC, id DESC` na API e por `position` dentro da geração. A paginação da API usa `limit`/`offset`; o frontend carrega 24 imagens e 12 gerações por página, com “carregar mais”.

### Integração com o ComfyUI

- Rotas prefixadas: `/api/system_stats`, `/api/prompt`, `/api/history/{prompt_id}`, `/api/view`, `/api/interrupt`; WebSocket `/ws?clientId=...` em segundo plano só para progresso em tempo real. A conclusão nunca depende do WebSocket: `/api/history` é consultado a cada `engine_poll_interval_seconds`.
- O grafo fica em formato de API do ComfyUI. O `WorkflowTemplate` registra `name`, `mode`, `families` e `builder(spec) -> dict`. O template SD 1.5 (`WORKFLOW_VERSION = "sd15_txt2img@2"`) mantém os nós base `1`–`7` (`CheckpointLoaderSimple`, `CLIPTextEncode` x2, `EmptyLatentImage`, `KSampler`, `VAEDecode`, `SaveImage`) e adiciona, conforme necessário: `8` `VAELoader`, `9` `CLIPSetLastLayer`, `10`–`12` `LoraLoader` encadeados, `13` `LatentUpscale` + `14` `KSampler` (Hires fix), `15` `UpscaleModelLoader` + `16` `ImageUpscaleWithModel` + `17` `ImageScale` (Lanczos até a saída limitada). O nó de saída `7` é consultado primeiro em `_find_output_image`, com fallback para qualquer nó com `images`.
- Quando `hires_fix` está ligado, `ComfyEngine._combined_progress` soma os nós `5` e `14` no denominador `steps + hires_steps`, usando `node_progress(prompt_id, node_id)` do `ComfyClient`; o Hires só começa depois da primeira passada. Sem Hires, usa o progresso do nó `5` com fallback para o último progresso recebido.
- `VAE`, `upscaler` e LoRAs são validados pelo backend antes do enfileiramento; o builder ainda levanta `AssetNotInstalledError` se faltar um upscaler ao montar o grafo.
- `ComfyClient` mantém o WebSocket do ComfyUI reconectando com backoff e armazena os últimos `MAX_TRACKED_PROGRESS=32` progressos/erros por `prompt_id`. `ComfyEngine` limpa esse estado ao final de cada geração.
- `ComfyEngine` aplica timeout global (`generation_timeout_seconds`) e cancela via `interrupt()`. Erros de validação do workflow retornam detalhes dos nós em português quando possível.

### Catálogo de modelos

`ModelCatalog` varre recursivamente a pasta de checkpoints, ignora arquivos ocultos e aceita `.safetensors`, `.ckpt`, `.pt`, `.pth`. A família é inferida pelo nome (`detect_model_family`): tokens/compostos para `flux`, `sd3`, `sdxl` (`xl`, `pony`, `illustrious`, etc.); o restante é tratado como `sd15`. Somente `SUPPORTED_MODEL_FAMILIES = {"sd15"}` é executável na v1; os demais aparecem no catálogo com `supported: false` e um motivo em português.

Os metadados curados (`CURATED_MODELS`, `CURATED_VAES`, `CURATED_UPSCALERS`) adicionam nome de exibição, descrição, licença, recomendação e prioridade por nome de arquivo; arquivos desconhecidos continuam sendo listados com nome derivado. A partir de `models_dir.parent`, o catálogo também escaneia `vae/`, `upscale_models/` e `loras/` (subpastas incluídas, caminhos relativos em `name`). `default_vae`/`default_upscaler` escolhem o primeiro recomendado; `resolve_vae("auto")` cai para o `embedded` se não houver VAE dedicado. O padrão de checkpoint é `SHADOW_DEFAULT_MODEL` se existir; senão prefere finetunes curados recomendados (DreamShaper 8, Realistic Vision V6.0) e depois qualquer SD 1.5 instalado, deixando o base como comparação.

### Armazenamento de imagens

`ImageStorage`:
- Valida a imagem com Pillow (inclusive `verify()`), preservando os bytes originais para JPEG e WEBP; outros formatos são reconvertidos para PNG.
- Para PNG, reencoda sem perdas com `PngImagePlugin.PngInfo` adicionando os chunks de texto comprimidos `shadowgenerator` (JSON com todos os parâmetros resolvidos, incluindo dimensões base/difusão/saída) e `parameters` (resumo textual). Assim o arquivo baixado mantém a receita reproduzível.
- Gera miniatura WebP limitada a `thumbnail_size` (padrão 512) com qualidade configurável. Imagens com transparência são achatadas sobre `(20, 20, 28)` apenas na miniatura; o arquivo original mantém o alpha.
- Usa escrita atômica com arquivo temporário e `os.replace`; arquivos são removidos em conjunto com os registros no banco.
- Caminhos são resolvidos apenas pelo nome do arquivo (`Path(...).name`), evitando travessia de diretório.

### API e eventos

- Rotas REST e WebSocket documentadas em [API.md](API.md).
- Erros de domínio (`ShadowError`) viram JSON `{"detail": "..."}` com `404` (não encontrado), `409` (conflito/estado ativo), `503` (motor offline/modelo ausente) ou `422` (modelo desconhecido/não suportado). Erros de validação Pydantic viram `422` com mensagens em português unidas por `;`.
- O `EventBus` faz fan-out por assinante com fila limitada a 256 eventos; assinantes lentos perdem o evento mais antigo em vez de bloquear a fila. O WS envia `hello` ao conectar e `heartbeat` a cada 20 s. Eventos são efêmeros: ao reconectar, o frontend recarrega saúde, modelos, imagens e gerações por REST e reconcilia o job ativo.

## Estrutura do frontend

```text
frontend/src/
  App.tsx                 composição, confirmações, reuso, rolagem e toasts
  main.tsx                React root + CSS global
  styles/global.css       tema escuro, variáveis, reset, acessibilidade
  types.ts                tipos espelhando schemas do backend + eventos WS
  lib/
    constants.ts          LIMITS, presets de resolução/qualidade/estilo, exemplos, rótulos
    form.ts               ComposerForm, sanitização, localStorage, plano de render, payload
    validation.ts         validação espelhando limites e regras de Hires/upscale/LoRA
    format.ts             bytes, tempo, VRAM, modelo, status, CFG, estilos/VAE
    metadata.ts           itens de metadados completos para Viewer e Lightbox
    api.ts                cliente fetch tipado + ApiError + mensagens
    chat.ts               helpers de chat (opções do composer, resumos, geração ao vivo)
    scrollLock.ts         bloqueio de scroll com contagem de referências
  hooks/
    studioReducer.ts      estado global puro (REST + eventos WS + ações)
    useStudio.ts          cargas REST, resync, submit, cancelar, excluir, toasts
    useChat.ts            sessões, mensagens, criação automática de conversa e envio
    useSocket.ts          WebSocket com reconexão exponencial (1–15 s)
    useToasts.ts          lista de toasts com auto-dismissão
  components/
    Header/               marca, navegação Estúdio/Chat, Novo chat, status do motor/fila
    EngineBanner/         avisos de motor offline, servidor offline, sem modelo
    Composer/             modelo/estilo, exemplos, construtor de prompt, resoluções,
                          qualidade, LoRAs, Hires/VAE/amostragem no avançado
    Viewer/               progresso ao vivo com passos totais, imagem e metadados
    Chat/                 conversas persistentes, bolhas, prompt efetivo, cartões de geração
    Gallery/              abas Galeria/Histórico, miniaturas, paginação
    Lightbox/             visualização em tela cheia, teclado, foco preso
    ConfirmDialog/        confirmação acessível (alertdialog), foco preso
    Toasts/               notificações aria-live
    Icons.tsx             ícones SVG inline (sem dependências externas)
```

- O chat usa `useChat` separado do reducer principal: carrega `/api/chat/conversations`, cria conversa automaticamente ao enviar a primeira mensagem de um “Novo chat”, atualiza a lista lateral e resolve o estado ao vivo de cada geração vinculada a partir de `state.generations` (WS) com fallback para o snapshot `ChatMessage.generation`. O envio usa as opções atuais do `ComposerForm` convertidas por `chatOptionsFromRequest`; o bot local não exige prompt manual no composer. O botão **Novo chat** fica no cabeçalho e na área do chat, e a exclusão de conversa pede confirmação sem remover imagens da galeria.

### Estado e sincronização

- `studioReducer` concentra transições puras e testáveis: cargas REST, upsert de geração, progresso, criação/remoção de imagens, remoção de gerações, seleção, lightbox e status do socket.
- Regras importantes:
  - Estado terminal é final: respostas HTTP atrasadas ou eventos de progresso fora de ordem não reativam um job `completed`/`failed`/`cancelled` (regressão coberta por testes).
  - Ao concluir com imagens, a primeira imagem da geração é selecionada automaticamente e o próximo job ativo (primeiro `running`, depois primeiro `queued`) é acompanhado.
  - `generation.deleted` desconta de `imagesTotal` apenas imagens que ainda estavam na lista, evitando contagem dupla quando `image.deleted` já removeu a última imagem.
  - O job ativo é escolhido por `pickActiveJob` (running tem prioridade sobre queued).
- `useStudio` mantém `useReducer` + refs para leituras assíncronas consistentes, evita toasts duplicados de término com `notifiedFinishRef`, e trata cancelamento de job na fila (já terminal na resposta) versus em execução (terminal via WS). Se o WebSocket estiver offline durante uma exclusão, o estado local é atualizado manualmente e o `resync` na reconexão corrige divergências.
- `ComposerForm` é persistido em `localStorage` com debounce de 300 ms na chave `shadowgenerator.composer.v1`; `sanitizeForm` protege contra JSON inválido, valores fora de faixa e campos legados (ex.: negativo vazio antigo recebe a sugestão em inglês; formulários novos respeitam negativo vazio). O modelo selecionado é reconciliado com o catálogo suportado; no reuso de uma imagem, VAE/upscaler/LoRAs ausentes caem para padrões seguros.
- `lib/form.ts` espelha `RenderPlan`/`clampOutputDimensions`/`diffusionExceedsLimit` do backend, estima tokens do CLIP, compõe o construtor de prompt e calcula patches dos presets de qualidade. `useStudio` carrega `vaes`, `upscalers`, `loras`, `defaultVae`, `defaultUpscaler` e `styles` de `/api/models` para o reducer/Composer.
- Viewer e Lightbox compartilham `imageMetaItems`, exibindo resolução base → final, passos base + Hires, CFG, amostrador/agendador, estilo, VAE, Clip Skip, Hires, upscale e LoRAs.
- O design é escuro, com destaque âmbar/dourado, sem fontes ou assets externos; o layout tem duas colunas no desktop (Composer + Viewer fixo/sticky) e coluna única no mobile. Componentes modal usam portal, `role="dialog"`/`alertdialog`, foco preso, fechamento por Escape e bloqueio de scroll do body compartilhado.

## Preparação para recursos futuros

A arquitetura já oferece os pontos de encaixe abaixo. Em todos os casos, a fila, o WebSocket, o armazenamento e a maior parte do frontend continuam reutilizáveis.

### 1. Modos e novos parâmetros (img2img, inpainting, outpainting, ControlNet, IP-Adapter, LoRAs)

1. **Backend – domínio/limites:** adicione o novo modo em `SUPPORTED_MODES` (`constants.py`) e campos/validadores em `GenerationRequest` (`schemas.py`). Parâmetros específicos podem ir para um campo estruturado e ser persistidos em `Generation.params` (JSON já existente) ou em colunas dedicadas; mantenha validação estrita e `extra="forbid"`.
2. **Backend – motor:** estenda `GenerationSpec` com os novos dados (imagem de referência, máscara, força de denoise, força de ControlNet, lista de LoRAs etc.).
3. **Backend – workflows:** crie um módulo em `engine/workflows/` e registre um `WorkflowTemplate(mode=..., families=..., builder=...)`. O `WorkflowRegistry.resolve(mode, family)` e `GenerationQueue` já são agnósticos ao grafo. Exemplos de nós: `LoadImage`, `VAEEncode` + `KSampler(denoise<1)` para img2img; `LoadImageMask`/`SetLatentNoiseMask` + `VAEEncodeForInpaint` para inpainting; `EmptyImage`/`ImagePadForOutpaint` para outpainting; `ControlNetLoader` + `ControlNetApplyAdvanced` para ControlNet; `IPAdapterModelLoader`/`IPAdapterAdvanced` para IP-Adapter; `LoraLoader` (encadeado entre checkpoint e sampler/CLIP) para LoRAs. Informe todas as dependências de modelo em `ModelCatalog`/mensagens de erro.
4. **Backend – uploads:** adicione rotas para enviar imagens de referência/máscara/control (armazenamento validado com Pillow, limites de tamanho, nomes gerados por UUID, pasta própria em `data/uploads/`, associação ao job). O `ComfyClient` pode enviar a imagem ao ComfyUI (`POST /api/upload/image`) ou o workflow pode usar um caminho já disponível no input do ComfyUI; documente a escolha e limpe arquivos temporários ao final.
5. **Frontend:** adicione seletor de modo no Composer e componentes de upload/preview com validação; estenda `GenerationRequest`, `types.ts`, `buildGenerationRequest`, `applyImageToForm` e a renderização de metadados (ex.: denoise, LoRA, imagem de origem). O reducer e a galeria não precisam mudar de estrutura; `ImageOut` pode ganhar campos opcionais.

### 2. Personagens/LoRA e pós-processamento futuro

- LoRAs já são descobertos em `models/loras`, aplicados com `LoraLoader` (força modelo e CLIP) e registrados em `Generation.params`/`Image.meta`/PNG. Identidade de personagem pode ser modelada como um perfil (tabela `characters` futura com nome, imagens de referência, prompt-base, embeddings/LoRA, seed padrão). A geração referencia o personagem e copia um snapshot dos parâmetros resolvidos para `params`, garantindo reprodutibilidade mesmo se o perfil mudar depois. Reaproveite os uploads e o registro de workflows acima; o frontend ganha um seletor de personagem no Composer e um gerenciador de perfis.
- O upscale com modelo já faz parte do workflow (`15`–`17`) e é registrado nos metadados. Pós-processamentos futuros podem ser nós adicionais no mesmo grafo (por exemplo, tiling explícito, nitidez/contraste ou restauração de rostos com Impact Pack) ou um endpoint derivado `POST /api/images/{id}/upscale` que crie uma geração/job filho sem refazer a difusão. Registre a imagem de origem em `Image.meta`/`params` e salve o resultado via `ImageStorage` com o mesmo fluxo de eventos (`image.created`, `generation.updated`).
- Os IDs de saída continuam sendo descobertos por `_find_output_image`; se o workflow tiver múltiplos nós de saída, padronize o nó principal em `OUTPUT_NODE_ID` ou estenda o contrato de saída.

### 4. Remoção de fundo / fundo transparente

- Prefira um workflow/pós-processamento do ComfyUI (nó de remoção de fundo) ou uma etapa local dedicada acionada após a geração; o `ImageStorage` já preserva PNG/WEBP com alpha e achata apenas a miniatura WebP.
- Adicione um campo de formato/transparência na resposta e um parâmetro no Composer; o download continuará usando o arquivo original via `GET /api/images/{id}/download`.

### 5. Biblioteca de modelos (SDXL, Flux quantizado etc.)

- `ModelCatalog` já lista checkpoints/VAEs/upscalers/LoRAs com metadados curados e bloqueia famílias não suportadas; o script `scripts/download_models.sh` mantém o catálogo de downloads com URL, tamanho, licença e SHA-256. Para habilitar outra família, implemente templates para ela, ajuste `SUPPORTED_MODEL_FAMILIES` e as heurísticas de detecção, e revise os limites de resolução/VRAM (modelos maiores exigem defaults menores e/ou quantização).
- Uma tela de biblioteca dentro do app pode consumir `GET /api/models`, mostrar tamanho/família/estado e, opcionalmente, disparar downloads verificados por checksum. Evite expor escrita arbitrária no sistema de arquivos: restrinja a uma pasta de modelos e valide nomes/URLs; o catálogo curado pode ser compartilhado entre script e backend.
- Flux/SDXL quantizados normalmente exigem nós e arquivos adicionais no ComfyUI; trate cada variante como um template e um perfil de limites no backend e no frontend.

### 6. Gerenciamento de workflows

- Hoje o registro é em código (`WorkflowTemplate`). Para workflows editáveis, persista grafos no formato de API do ComfyUI (tabela própria ou pasta com JSON versionado), valide o grafo e registre/construa um `WorkflowTemplate` a partir dele. A resolução continua por `(mode, family, workflow_id)`; os IDs de saída podem ser detectados percorrendo nós com `images` (o fallback já existe) ou declarados no template.
- Exponha o workflow escolhido/versão em `Generation.params` e na API para auditoria e reprodutibilidade; no frontend, adicione um seletor na seção avançada sem alterar o restante do fluxo.

## Decisões de projeto e limitações conhecidas

- **Um worker por GPU:** simplifica o controle de VRAM e evita concorrência que causaria OOM em 6 GB. Jobs ficam na fila do backend antes de chegar ao ComfyUI.
- **ComfyUI como única engine de difusão:** cumpre o requisito de não reimplementar difusão e permite novos recursos via workflows; por outro lado, adicionar suporte exige instalar nós/modelos no ComfyUI.
- **WebSocket + polling:** o progresso é rápido via WebSocket, mas a confiabilidade não depende dele; o backend consulta `/history` e o frontend ressincroniza por REST ao conectar.
- **SQLite + arquivos locais:** simples, portátil e offline; adequado a uso pessoal. Não há migrações Alembic ainda (`create_all` cria o esquema); ao alterar colunas existentes, adicione migração ou estratégia de atualização.
- **Sem autenticação:** a aplicação assume uso local em `127.0.0.1`. Expor na rede exige proxy reverso com autenticação/TLS e revisão de CORS.
- **Somente `txt2img` + SD 1.5 na v1:** catálogo e UI deixam explícito o que não é suportado; toda a arquitetura de fila, API, eventos, storage e extensão já está pronta para os próximos modos/famílias.
- **Testes:** o backend usa um `FakeEngine` nos testes (rápidos, determinísticos, sem GPU); o frontend testa módulos puros e o reducer em ambiente Node. A validação real com ComfyUI/GPU deve ser feita manualmente ou em teste de integração separado.
