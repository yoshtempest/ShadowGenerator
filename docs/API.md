# Referência da API

Base local padrão: `http://127.0.0.1:8000`

- Documentação interativa (Swagger): `GET /api/docs`
- Esquema OpenAPI: `GET /api/openapi.json`
- Formato: JSON (`application/json`), exceto arquivos de imagem e o WebSocket.
- Todos os erros de domínio retornam `{"detail": "mensagem em português"}`. Erros de validação retornam `422` com mensagens concatenadas por `;`.

| Código | Significado típico |
| --- | --- |
| `200` | Consulta, cancelamento ou remoção bem-sucedidos (cancelamento retorna `GenerationOut`) |
| `201` | Conversa/mensagem do chat criada (`/api/chat/...`) |
| `202` | Geração aceita na fila (`POST /api/generations`) |
| `204` | Exclusão bem-sucedida (sem corpo) |
| `404` | Geração/imagem não encontrada ou arquivo ausente no disco |
| `409` | Conflito: cancelar/excluir geração não ativa, excluir imagem de geração ativa |
| `422` | Dados inválidos, modelo/VAE/upscaler/LoRA desconhecido ou não instalado, família não suportada |
| `503` | ComfyUI offline ou nenhum checkpoint instalado |

## Limites e padrões

| Campo | Regra |
| --- | --- |
| `prompt` | Obrigatório, sem espaços nas pontas, 1–2.000 caracteres (recomendado em inglês) |
| `negative_prompt` | 0–2.000 caracteres (padrão `""`) |
| `model` | Nome relativo na pasta de checkpoints; omitido/vazio usa o padrão |
| `width`, `height` | 256–1.536, múltiplos de 8, `width * height <= 1.048.576` (padrões 512×512) |
| `count` | 1–4 (padrão 1) |
| `seed` | `-1` (aleatória) ou 0–4.294.967.295 (padrão `-1`); cada imagem usa `(seed_base + posição) % 2**32` |
| `steps` | 1–60 (padrão **20**; máx. **35** no perfil `low`) |
| `cfg` | 1–12 (padrão **7**, aviso acima de 9), arredondado para 2 casas |
| `mode` | `"txt2img"` ou `"img2img"` (nesta rota); upscale sob demanda em `POST /api/images/{id}/upscale` |
| `hires_mode` | `"auto"` (pixel-space se houver upscaler instalado), `"pixel"` ou `"latent"` |
| `detail_enhance` | `"off"`, `"subtle"` (`FreeU_V2` + `RescaleCFG`) ou `"strong"` (`+ PAG`) |
| `sharpen` | booleano; Unsharp Mask sutil pós-geração |
| `web_search` | booleano (padrão `false`); quando `true`, consulta a **Tempest-AI** antes de gerar para enriquecer o prompt com detalhes visuais concretos (requer `SHADOW_TEMPEST_API_KEY`) |
| `source_image_id` / `denoise` | Obrigatório em `img2img`; `denoise` entre 0,15 e 0,9 (padrão 0,38) |
| Famílias de modelo | `sd15` e `sdxl` executáveis; `flux`/`sd3` aparecem desabilitadas |
| `sampler` | `dpmpp_2m` (padrão), `dpmpp_2m_sde`, `dpmpp_3m_sde`, `euler`, `euler_ancestral`, `heun` |
| `scheduler` | `karras` (padrão), `normal`, `exponential`, `sgm_uniform`, `simple` |
| `clip_skip` | 1–4 (padrão 1) |
| `style` | `none` (padrão), `realistic`, `fantasy`, `digital_art`, `cinematic`, `anime`, `editorial` |
| `vae` | `auto` (padrão: VAE instalado preferido ou embutido), `embedded`, ou arquivo de `models/vae` |
| `hires_fix` | booleano (padrão `false` na API) |
| `hires_scale` | 1,2–2,0 (padrão 1,5; máx. 1,5 em bases ≥ 512×768 no perfil `low`) |
| `hires_denoise` | 0,2–0,8 (padrão 0,45) |
| `hires_steps` | 1–60 (padrão **12**; máx. **15** no perfil `low`; orçamento `steps + hires_steps` ≤ 50 no `low` / 60 no `balanced`) |
| `upscale_factor` | `0` (padrão), `2` ou `4` (no perfil `low`, não combina com Hires > 1,5× e limita `count` a 1) |
| `upscaler` | Nome em `models/upscale_models`; se omitido, usa o recomendado instalado |
| `loras` | Lista de 0–3 objetos `{"name", "strength_model", "strength_clip"}`; forças 0–1,5 (padrão 0,8); nomes únicos |
| Resolução de difusão | Após Hires: lado máximo 1.536 px e máximo de 1,4 MP (`low`) ou 1,5 MP (`balanced`) |
| Saída final | Após upscale: lado máximo 1.536 px / ~2,36 MP (`low`) ou 2.048 px / 4,19 MP (`balanced`) |
| Famílias de modelo | Apenas `sd15` executável; outras aparecem no catálogo como não suportadas |

O estilo escolhido é aplicado **no backend**: `prompt` e `negative_prompt` retornados em `GenerationOut`/`ImageOut` são o texto final enviado ao motor; o texto digitado pelo usuário fica em `original_prompt` e `original_negative_prompt`.

## Objetos

### `GenerationRequest`

```json
{
  "prompt": "medieval warrior wearing ornate golden armor, holding a flaming sword, dark atmospheric background, dramatic cinematic lighting, volumetric fog, highly detailed, sharp focus, fantasy concept art, epic composition",
  "negative_prompt": "low quality, worst quality, lowres, blurry, deformed, disfigured, bad anatomy, bad hands, extra fingers, watermark, text",
  "model": "DreamShaper_8_pruned.safetensors",
  "width": 512,
  "height": 768,
  "count": 1,
  "seed": -1,
  "steps": 25,
  "cfg": 7.0,
  "mode": "txt2img",
  "sampler": "dpmpp_2m",
  "scheduler": "karras",
  "clip_skip": 1,
  "style": "fantasy",
  "vae": "auto",
  "hires_fix": true,
  "hires_scale": 1.5,
  "hires_denoise": 0.45,
  "hires_steps": 15,
  "upscale_factor": 0,
  "loras": []
}
```

Todos os campos além de `prompt` são opcionais; campos não enviados usam os padrões. Campos desconhecidos são rejeitados (`extra="forbid"`).

### `ImageOut`

```json
{
  "id": "3badf4dc-2c30-4a7d-8b90-6a1a0a9e2f11",
  "generation_id": "01154010-9d2f-4b6c-9c21-8e5c3e0c1a2b",
  "position": 0,
  "seed": 12345,
  "width": 768,
  "height": 1152,
  "base_width": 512,
  "base_height": 768,
  "file_size": 976480,
  "created_at": "2026-12-30T01:30:17.391267Z",
  "prompt": "medieval warrior ... , epic fantasy concept art, dramatic cinematic lighting, volumetric fog, intricate details, highly detailed, matte painting, sharp focus",
  "original_prompt": "medieval warrior ...",
  "negative_prompt": "low quality, ... , photo, low detail, blurry, flat lighting",
  "original_negative_prompt": "low quality, ...",
  "model": "DreamShaper_8_pruned.safetensors",
  "mode": "txt2img",
  "steps": 25,
  "cfg": 7.0,
  "sampler": "dpmpp_2m",
  "scheduler": "karras",
  "style": "fantasy",
  "clip_skip": 1,
  "vae": "vae-ft-mse-840000-ema-pruned.safetensors",
  "hires_fix": true,
  "hires_scale": 1.5,
  "hires_denoise": 0.45,
  "hires_steps": 15,
  "upscale_factor": 0,
  "upscaler": null,
  "loras": [],
  "url": "/api/images/3badf4dc-.../file",
  "thumbnail_url": "/api/images/3badf4dc-.../thumbnail",
  "download_url": "/api/images/3badf4dc-.../download"
}
```

`width`/`height` são as dimensões finais do arquivo; `base_width`/`base_height` são as dimensões base solicitadas. Quando `vae` é `auto`, o campo retorna o VAE efetivamente resolvido (por exemplo, `vae-ft-mse-840000-ema-pruned.safetensors` ou `embedded`).

### `GenerationOut`

```json
{
  "id": "01154010-9d2f-4b6c-9c21-8e5c3e0c1a2b",
  "status": "running",
  "mode": "txt2img",
  "prompt": "medieval warrior ...",
  "original_prompt": "medieval warrior ...",
  "negative_prompt": "low quality, ...",
  "original_negative_prompt": "low quality, ...",
  "model": "DreamShaper_8_pruned.safetensors",
  "width": 512,
  "height": 768,
  "output_width": 768,
  "output_height": 1152,
  "count": 1,
  "seed": 12345,
  "steps": 25,
  "cfg": 7.0,
  "sampler": "dpmpp_2m",
  "scheduler": "karras",
  "style": "fantasy",
  "clip_skip": 1,
  "vae": "vae-ft-mse-840000-ema-pruned.safetensors",
  "hires_fix": true,
  "hires_scale": 1.5,
  "hires_denoise": 0.45,
  "hires_steps": 15,
  "upscale_factor": 0,
  "upscaler": null,
  "loras": [],
  "progress": 33.3,
  "current_step": 11,
  "total_steps": 35,
  "current_image": 0,
  "queue_position": null,
  "error": null,
  "created_at": "2026-12-30T01:30:16.906845Z",
  "started_at": "2026-12-30T01:30:16.915840Z",
  "completed_at": null,
  "images": []
}
```

`status`: `queued`, `running`, `completed`, `failed`, `cancelled`. `seed` da geração é a seed base solicitada (`-1` quando aleatória); a seed efetiva de cada imagem está em `ImageOut.seed`. `total_steps = count * (steps + hires_steps quando hires_fix)`; `output_width`/`output_height` refletem o plano de renderização (Hires + upscale limitado).

## Sistema

### `GET /api/health`

Retorna o estado do backend, do motor e da fila.

```bash
curl -s http://127.0.0.1:8000/api/health
```

```json
{
  "status": "ok",
  "name": "ShadowGenerator",
  "version": "0.1.0",
  "engine": {
    "online": true,
    "url": "http://127.0.0.1:8188",
    "version": "0.50.0",
    "device_name": "cuda:0 NVIDIA GeForce GTX 1660 SUPER : cudaMallocAsync",
    "vram_total_mb": 6143,
    "vram_free_mb": 1955,
    "error": null,
    "checked_at": "2026-12-30T01:34:35.047061Z"
  },
  "queue": { "queued": 0, "running": 0 },
  "tempest": { "configured": true, "url": "https://ai.buscar.app.br" }
}
```

### `POST /api/prompts/research`

Pesquisa um assunto na web via **Tempest-AI** (`GET /api/searxng/search`, `POST /api/extract` quando necessário e `POST /api/openai/v1/chat/completions` com fallback determinístico) e devolve um prompt visual enriquecido em inglês, resumo em pt-BR e fontes clicáveis. Requer `SHADOW_TEMPEST_API_KEY` no `.env` (retorna `503` se não configurado ou `502` em caso de falha na Tempest-AI).

```bash
curl -s -X POST http://127.0.0.1:8000/api/prompts/research \
  -H 'Content-Type: application/json' \
  -d '{"prompt": "Goku of Dragon Ball anime", "style": "anime"}'
```

```json
{
  "original_prompt": "Goku of Dragon Ball anime",
  "enriched_prompt": "Goku from Dragon Ball anime, spiky wild black hair, orange martial arts gi over blue undershirt, blue wristbands and sash, Kame kanji emblem, dynamic anime cel shading",
  "summary": "Goku: cabelo preto espetado, quimono laranja com camiseta e faixas azuis no estilo anime Dragon Ball.",
  "query": "Goku of Dragon Ball anime appearance visual design",
  "sources": [
    {
      "title": "Son Goku - Dragon Ball Wiki",
      "url": "https://...",
      "snippet": "..."
    }
  ],
  "used_llm": true,
  "used_extract": false,
  "cached": false
}
```

### `GET /api/models`

Lista checkpoints, VAEs, upscalers, LoRAs e estilos disponíveis. Inclui modelos de outras famílias com `supported: false`, `family` e `reason`; assets instalados trazem tamanho, licença, descrição e marcação de recomendado.

```bash
curl -s http://127.0.0.1:8000/api/models
```

```json
{
  "models": [
    {
      "name": "DreamShaper_8_pruned.safetensors",
      "display_name": "DreamShaper 8",
      "family": "sd15",
      "supported": true,
      "reason": null,
      "size_bytes": 2132625894,
      "is_default": true,
      "description": "Versátil: fantasia, ilustração, retratos e cenas gerais.",
      "license": "CreativeML OpenRAIL-M",
      "recommended": true
    },
    {
      "name": "v1-5-pruned-emaonly.safetensors",
      "display_name": "Stable Diffusion 1.5 (base)",
      "family": "sd15",
      "supported": true,
      "reason": null,
      "size_bytes": 4265146304,
      "is_default": false,
      "description": "Checkpoint original de pesquisa; útil para comparação.",
      "license": "CreativeML OpenRAIL-M",
      "recommended": false
    }
  ],
  "default_model": "DreamShaper_8_pruned.safetensors",
  "models_dir": "/home/Marcelo/projects/ShadowGenerator/engine/ComfyUI/models/checkpoints",
  "supported_families": ["sd15"],
  "vaes": [
    {
      "name": "vae-ft-mse-840000-ema-pruned.safetensors",
      "display_name": "VAE MSE 840000 (recomendado)",
      "size_bytes": 334641190,
      "recommended": true,
      "description": "VAE oficial afinado no MSE: melhora cor, contraste e rostos.",
      "license": "CreativeML OpenRAIL-M"
    }
  ],
  "upscalers": [
    {
      "name": "RealESRGAN_x4plus.pth",
      "display_name": "Real-ESRGAN x4plus",
      "size_bytes": 67040989,
      "recommended": true,
      "description": "Upscale 4× para fotografia e uso geral.",
      "license": "BSD-3-Clause (Real-ESRGAN)"
    }
  ],
  "loras": [],
  "default_vae": "vae-ft-mse-840000-ema-pruned.safetensors",
  "default_upscaler": "RealESRGAN_x4plus.pth",
  "styles": [
    {
      "id": "fantasy",
      "label": "Fantasia épica",
      "description": "Concept art épica, iluminação dramática e névoa volumétrica.",
      "suffix": "epic fantasy concept art, dramatic cinematic lighting, volumetric fog, intricate details, highly detailed, matte painting, sharp focus",
      "negative_extra": "photo, low detail, blurry, flat lighting"
    }
  ]
}
```

O padrão de checkpoint é `SHADOW_DEFAULT_MODEL` se existir; caso contrário, prefere finetunes curados recomendados (DreamShaper 8, Realistic Vision V6.0) e depois qualquer outro SD 1.5.

## Gerações

### `POST /api/generations` → `202`

Cria uma geração enfileirada. Retorna `503` se o ComfyUI estiver offline ou se não houver checkpoint instalado; `422` para modelo/asset desconhecido ou não instalado, campos inválidos ou limites de difusão/saída excedidos. O `model` e o `vae` solicitados são resolvidos e registrados na geração.

```bash
curl -s -X POST http://127.0.0.1:8000/api/generations \
  -H 'Content-Type: application/json' \
  -d '{
    "prompt": "medieval warrior wearing ornate golden armor, holding a flaming sword, dark atmospheric background, dramatic cinematic lighting, volumetric fog, highly detailed, sharp focus, fantasy concept art, epic composition",
    "negative_prompt": "low quality, worst quality, lowres, blurry, deformed, disfigured, bad anatomy, bad hands, extra fingers, watermark, text",
    "width": 512,
    "height": 768,
    "count": 1,
    "seed": 42,
    "steps": 25,
    "cfg": 7.0,
    "sampler": "dpmpp_2m",
    "scheduler": "karras",
    "style": "fantasy",
    "vae": "auto",
    "hires_fix": true,
    "hires_scale": 1.5,
    "hires_denoise": 0.45,
    "hires_steps": 15,
    "upscale_factor": 0
  }'
```

### `GET /api/generations`

Lista as gerações mais recentes primeiro.

| Query | Padrão | Limites |
| --- | --- | --- |
| `limit` | `20` | 1–100 |
| `offset` | `0` | >= 0 |

```bash
curl -s 'http://127.0.0.1:8000/api/generations?limit=12&offset=0'
```

Resposta: `{"items": [GenerationOut], "total": 3, "limit": 12, "offset": 0}`.

### `GET /api/generations/{generation_id}`

Detalhe de uma geração, incluindo imagens concluídas e `queue_position` quando aplicável. `404` se não existir.

### `POST /api/generations/{generation_id}/cancel`

- **Na fila (`queued`):** remove da fila e retorna a geração já com `status: "cancelled"`; publica `generation.updated` e `queue.updated`.
- **Em execução (`running`):** sinaliza cancelamento e interrompe o ComfyUI; retorna imediatamente o snapshot ainda `running`. A transição para `cancelled` chega pelo WebSocket (`generation.updated`).
- **Já finalizada:** `409`.

```bash
curl -s -X POST http://127.0.0.1:8000/api/generations/<id>/cancel
```

### `DELETE /api/generations/{generation_id}` → `204`

Remove a geração, suas imagens e arquivos do disco. Bloqueado com `409` se a geração estiver ativa (`queued`/`running`). Publica `generation.deleted` com todos os `image_ids`. `404` se não existir.

## Imagens

### `GET /api/images`

Lista imagens mais recentes primeiro.

| Query | Padrão | Limites |
| --- | --- | --- |
| `limit` | `30` | 1–100 |
| `offset` | `0` | >= 0 |

Resposta: `{"items": [ImageOut], "total": 3, "limit": 30, "offset": 0}`.

### `GET /api/images/{image_id}`

Metadados da imagem (`ImageOut`). `404` se não existir.

### `GET /api/images/{image_id}/file`

Entrega o arquivo original no formato armazenado (PNG/JPEG/WEBP) com `Cache-Control: public, max-age=31536000, immutable`.

### `GET /api/images/{image_id}/thumbnail`

Entrega a miniatura WebP (`image/webp`). Se a miniatura não existir, entrega o arquivo original como fallback. Também imutável em cache.

### `GET /api/images/{image_id}/download`

Entrega o arquivo original como anexo (`Content-Disposition: attachment`) com nome `shadow-<8 primeiros caracteres do id>-seed-<seed>.<ext>` e `Cache-Control: no-store`.

Imagens PNG baixadas carregam metadados embutidos em chunks de texto comprimidos:

- **`shadowgenerator`**: JSON com `software`, prompts final e original, negativo final e original, modelo, seed, steps, CFG, sampler, scheduler, estilo, Clip Skip, VAE resolvido, Hires (`hires_fix`, `hires_scale`, `hires_denoise`, `hires_steps`), upscale (`upscale_factor`, `upscaler`), `loras`, dimensões base/difusão/saída (`base_*`, `diffusion_*`, `output_*`, `width`, `height`).
- **`parameters`**: resumo textual estilo A1111 com prompt, negativo, steps, sampler, scheduler, CFG, seed, tamanho, modelo, VAE e Clip Skip.

```bash
curl -OJ http://127.0.0.1:8000/api/images/<id>/download
```

### `POST /api/images/{image_id}/upscale` → `202`

Enfileira um aprimoramento HD (upscale 2× ou 4× sob demanda) a partir de uma imagem já gerada, com refino leve opcional (`refine: true`, `denoise: 0.28`, `steps: 10`) e nitidez sutil (`sharpen: true`). A imagem resultante mantém `source_image_id` e `source_image_url` para o comparador Antes/Depois.

```bash
curl -s -X POST http://127.0.0.1:8000/api/images/<id>/upscale \
  -H 'Content-Type: application/json' \
  -d '{"upscale_factor": 2, "refine": false, "sharpen": true}'
```

### `DELETE /api/images/{image_id}` → `204`

- Remove a imagem e seus arquivos. Se for a **última imagem** da geração, remove também a geração e publica `image.deleted` seguido de `generation.deleted` com o mesmo `image_ids`.
- Se a geração tiver outras imagens, mantém a geração e publica `image.deleted` seguido de `generation.updated`.
- `409` se a geração estiver ativa; `404` se a imagem não existir.

## Chat criativo

O chat criativo é **100% local e determinístico** (sem LLM externo obrigatório). Cada conversa persiste no SQLite (`chat_conversations` e `chat_messages`) e mantém o contexto em `Conversation.state` (`current_prompt`, `previous_prompts`, `turn_count`, `last_intent`, `last_user_message`). Os turnos podem reutilizar a fila normal de gerações e todas as validações de perfil/limites, registrando o prompt efetivo em `Generation.original_prompt`/`Image.original_prompt` e o texto do usuário na mensagem.

Comandos e intenções reconhecidos em pt-BR (e termos equivalentes em inglês):

- `adicione ...`, `remova ...`, `mude o fundo para ...` e variações: evoluem a cena acumulando o contexto anterior;
- `nova cena: ...` (ou `nova cena` para limpar o contexto): começa uma descrição independente;
- `outra versão` / `regenere`: repete a cena com seed aleatória (`seed: -1`);
- `/desfazer`: restaura o prompt anterior;
- `/contexto` e `/ajuda`: mostram o contexto atual e os comandos disponíveis.

Limites: mensagem com 1–2.000 caracteres (espaços colapsados) e título com até 120 caracteres. A mensagem do bot e o vínculo com a geração ficam em `ChatMessage` (`role: user|assistant`, `generation_id`, `meta.intent`, `meta.effective_prompt`, `meta.context_used`). Se o ComfyUI estiver offline, o histórico e o contexto continuam sendo salvos e a resposta do bot informa que a geração não pôde ser iniciada.

| Método e rota | Descrição |
| --- | --- |
| `GET /api/chat/conversations?limit=30&offset=0` | Lista conversas por `updated_at` decrescente (`{"items", "total", "limit", "offset"}`; `limit` 1–100) |
| `POST /api/chat/conversations` → `201` | Cria uma conversa vazia; corpo opcional `{"title": "..."}` (padrão `"Novo chat"`) |
| `GET /api/chat/conversations/{conversation_id}` | Detalhe com `state`, `messages` em ordem de `position` e snapshots de `GenerationOut` vinculados |
| `POST /api/chat/conversations/{conversation_id}/messages` → `201` | Processa a mensagem, salva as duas mensagens e enfileira a geração quando aplicável |
| `DELETE /api/chat/conversations/{conversation_id}` → `204` | Remove a conversa e suas mensagens (em cascata); gerações e imagens da galeria permanecem |

### `POST /api/chat/conversations/{conversation_id}/messages`

Corpo: `message` (obrigatório) e `generation` opcional com os mesmos campos de geração (`negative_prompt`, `model`, `width`, `height`, `count`, `seed`, `steps`, `cfg`, `sampler`, `scheduler`, `style`, `vae`, `hires_*`, `detail_enhance`, `sharpen`, `upscale_factor`, `loras` etc.; `prompt` não é enviado — o bot compõe o prompt efetivo). A rota valida as opções com as mesmas regras de `POST /api/generations`, inclusive limites do perfil `low`. Em caso de prompt vazio, parâmetro fora dos limites ou modelo inválido, retorna `422` sem gravar mensagens.

```bash
# 1. Criar conversa
CONV=$(curl -s -X POST http://127.0.0.1:8000/api/chat/conversations \
  -H 'Content-Type: application/json' -d '{}' | jq -r .id)

# 2. Primeira cena (com configurações de geração)
curl -s -X POST "http://127.0.0.1:8000/api/chat/conversations/$CONV/messages" \
  -H 'Content-Type: application/json' \
  -d '{
    "message": "Um guerreiro medieval com armadura dourada",
    "generation": {"width": 512, "height": 512, "steps": 20, "cfg": 7, "hires_fix": true, "hires_steps": 12}
  }'

# 3. Ajuste incremental — o bot lembra da cena anterior
curl -s -X POST "http://127.0.0.1:8000/api/chat/conversations/$CONV/messages" \
  -H 'Content-Type: application/json' \
  -d '{"message": "adicione um chapéu vermelho", "generation": {"width": 512, "height": 512, "steps": 20}}'

# 4. Consultar/retomar
curl -s "http://127.0.0.1:8000/api/chat/conversations/$CONV"
```

Resposta de um turno (`ChatTurnOut`):

```json
{
  "conversation": {
    "id": "...",
    "title": "Um guerreiro medieval com armadura dourada",
    "preview": "Atualizei a cena com o que você pediu e enviei para a fila.",
    "message_count": 4,
    "current_prompt": "a medieval warrior with golden armor, wearing a red hat",
    "created_at": "2026-12-30T01:30:00Z",
    "updated_at": "2026-12-30T01:31:00Z",
    "state": {
      "current_prompt": "a medieval warrior with golden armor, wearing a red hat",
      "previous_prompts": ["a medieval warrior with golden armor"],
      "turn_count": 2,
      "last_intent": "add",
      "last_user_message": "adicione um chapéu vermelho"
    },
    "messages": [
      {
        "id": "...",
        "conversation_id": "...",
        "role": "user",
        "content": "Um guerreiro medieval com armadura dourada",
        "position": 0,
        "generation_id": null,
        "generation": null,
        "meta": {"intent": "new_scene", "effective_prompt": "a medieval warrior with golden armor"},
        "created_at": "2026-12-30T01:30:00Z"
      }
    ]
  },
  "user_message": {"id": "...", "role": "user", "...": "..."},
  "assistant_message": {
    "id": "...",
    "role": "assistant",
    "content": "Atualizei a cena ...",
    "generation_id": "01154010-...",
    "generation": {"id": "01154010-...", "status": "queued", "...": "..."},
    "meta": {
      "intent": "add",
      "effective_prompt": "a medieval warrior with golden armor, wearing a red hat",
      "context_used": true,
      "prompt": "a medieval warrior with golden armor, wearing a red hat"
    }
  },
  "generation": {"id": "01154010-...", "status": "queued", "original_prompt": "a medieval warrior with golden armor, wearing a red hat"}
}
```

O progresso e as imagens do turno chegam pelos mesmos eventos `generation.created`, `generation.progress`, `generation.stage`, `generation.updated` e `image.created` do WebSocket. O frontend resolve o estado ao vivo pelo `generation_id` da mensagem.

## WebSocket

### `WS /ws`

Canal de eventos em tempo real. Ao conectar, o servidor envia `hello`; envia `heartbeat` a cada 20 segundos sem eventos. Eventos são apenas notificações: ao reconectar, ressincronize com as rotas REST.

Mensagem recebida do servidor (exemplo de cancelamento):

```json
{ "type": "generation.progress", "data": { "id": "...", "status": "running", "progress": 1.7, "current_step": 1, "current_image": 0, "total_steps": 60 } }
```

Tipos de evento:

| Tipo | `data` |
| --- | --- |
| `hello` | `{"version": "0.1.0"}` |
| `heartbeat` | `{"ts": "<ISO UTC>"}` |
| `generation.created` | `{"generation": GenerationOut}` |
| `generation.progress` | `{"id", "status", "stage", "stage_label", "progress", "current_step", "current_image", "total_steps"}` (`progress` limitado a 99% enquanto `running`) |
| `generation.stage` | mesmo payload de `generation.progress`, emitido a cada transição de estágio (`preparing`, `researching`, `base`, `hires`, `vae`, `upscale`, `saving`) |
| `generation.updated` | `{"generation": GenerationOut}` (inclui `stage`, `stage_label` e `metrics`; `progress = 100` somente quando `completed`) |
| `generation.deleted` | `{"id": "<generation_id>", "image_ids": ["..."]}` |
| `image.created` | `{"image": ImageOut}` |
| `image.deleted` | `{"id": "<image_id>", "generation_id": "<generation_id>"}` |
| `engine.status` | `{"engine": EngineStatus}` (publicado quando o estado do ComfyUI muda) |
| `queue.updated` | `{"queued": 0, "running": 1}` |

O frontend pode enviar mensagens, mas o servidor não define comandos de controle pelo WebSocket; cancelamento e exclusão são feitos via REST.

## Exemplo de acompanhamento completo

```bash
# 1. Criar a geração e capturar o ID (requer jq)
ID=$(curl -s -X POST http://127.0.0.1:8000/api/generations \
  -H 'Content-Type: application/json' \
  -d '{"prompt":"lighthouse on a stormy sea at dusk, dramatic clouds, cinematic lighting, highly detailed","width":512,"height":512,"steps":20,"seed":77,"style":"cinematic","hires_fix":true,"hires_steps":10}' \
  | jq -r .id)

# 2. Consultar até concluir (ou usar o WebSocket /ws no navegador/cliente)
watch -n 1 "curl -s http://127.0.0.1:8000/api/generations/$ID | jq '{status,progress,current_step,total_steps,images:[.images[].id]}'"

# 3. Baixar a primeira imagem (se quiser o arquivo como anexo)
IMG=$(curl -s http://127.0.0.1:8000/api/generations/$ID | jq -r '.images[0].id')
curl -OJ "http://127.0.0.1:8000/api/images/$IMG/download"
```
