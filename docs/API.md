# Referência da API

Base local padrão: `http://127.0.0.1:8000`

- Documentação interativa (Swagger): `GET /api/docs`
- Esquema OpenAPI: `GET /api/openapi.json`
- Formato: JSON (`application/json`), exceto arquivos de imagem e o WebSocket.
- Todos os erros de domínio retornam `{"detail": "mensagem em português"}`. Erros de validação retornam `422` com mensagens concatenadas por `;`.

| Código | Significado típico |
| --- | --- |
| `200` | Consulta, cancelamento ou remoção bem-sucedidos (cancelamento retorna `GenerationOut`) |
| `202` | Geração aceita na fila (`POST /api/generations`) |
| `204` | Exclusão bem-sucedida (sem corpo) |
| `404` | Geração/imagem não encontrada ou arquivo ausente no disco |
| `409` | Conflito: cancelar/excluir geração não ativa, excluir imagem de geração ativa |
| `422` | Dados inválidos, modelo desconhecido ou família não suportada |
| `503` | ComfyUI offline ou nenhum checkpoint instalado |

## Limites e padrões

| Campo | Regra |
| --- | --- |
| `prompt` | Obrigatório, sem espaços nas pontas, 1–2.000 caracteres |
| `negative_prompt` | 0–2.000 caracteres (padrão `""`) |
| `model` | Nome relativo na pasta de checkpoints; omitido/vazio usa o padrão |
| `width`, `height` | 256–1.536, múltiplos de 8, `width * height <= 1.048.576` (padrões 512×512) |
| `count` | 1–4 (padrão 1) |
| `seed` | `-1` (aleatória) ou 0–4.294.967.295 (padrão `-1`); cada imagem usa `(seed_base + posição) % 2**32` |
| `steps` | 1–60 (padrão 25) |
| `cfg` | 1–20 (padrão 7), arredondado para 2 casas |
| `mode` | Apenas `"txt2img"` na v1 |
| Famílias de modelo | Apenas `sd15` executável; outras aparecem no catálogo como não suportadas |

## Objetos

### `GenerationRequest`

```json
{
  "prompt": "Crie um guerreiro medieval utilizando uma armadura dourada, segurando uma espada flamejante, em um cenário sombrio.",
  "negative_prompt": "baixa qualidade, borrado, texto",
  "model": "v1-5-pruned-emaonly.safetensors",
  "width": 512,
  "height": 512,
  "count": 1,
  "seed": -1,
  "steps": 25,
  "cfg": 7.0,
  "mode": "txt2img"
}
```

`model` é opcional; campos não enviados usam os padrões. Campos desconhecidos são rejeitados (`extra="forbid"`).

### `ImageOut`

```json
{
  "id": "3badf4dc-2c30-4a7d-8b90-6a1a0a9e2f11",
  "generation_id": "01154010-9d2f-4b6c-9c21-8e5c3e0c1a2b",
  "position": 0,
  "seed": 12345,
  "width": 512,
  "height": 512,
  "file_size": 551480,
  "created_at": "2026-12-30T01:30:17.391267Z",
  "prompt": "Crie um guerreiro medieval...",
  "negative_prompt": "baixa qualidade, texto",
  "model": "v1-5-pruned-emaonly.safetensors",
  "mode": "txt2img",
  "steps": 12,
  "cfg": 7.0,
  "sampler": "dpmpp_2m",
  "scheduler": "karras",
  "url": "/api/images/3badf4dc-.../file",
  "thumbnail_url": "/api/images/3badf4dc-.../thumbnail",
  "download_url": "/api/images/3badf4dc-.../download"
}
```

### `GenerationOut`

```json
{
  "id": "01154010-9d2f-4b6c-9c21-8e5c3e0c1a2b",
  "status": "running",
  "mode": "txt2img",
  "prompt": "Crie um guerreiro medieval...",
  "negative_prompt": "baixa qualidade, texto",
  "model": "v1-5-pruned-emaonly.safetensors",
  "width": 512,
  "height": 512,
  "count": 1,
  "seed": 12345,
  "steps": 12,
  "cfg": 7.0,
  "sampler": "dpmpp_2m",
  "scheduler": "karras",
  "progress": 33.3,
  "current_step": 4,
  "total_steps": 12,
  "current_image": 0,
  "queue_position": null,
  "error": null,
  "created_at": "2026-12-30T01:30:16.906845Z",
  "started_at": "2026-12-30T01:30:16.915840Z",
  "completed_at": null,
  "images": []
}
```

`status`: `queued`, `running`, `completed`, `failed`, `cancelled`. `seed` da geração é a seed base solicitada (`-1` quando aleatória); a seed efetiva de cada imagem está em `ImageOut.seed` (e em `images[].seed` quando concluída).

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
  "queue": { "queued": 0, "running": 0 }
}
```

### `GET /api/models`

Lista os checkpoints encontrados, destaca o padrão e informa quais famílias são suportadas. Também inclui modelos desabilitados com `supported: false`, `family` e `reason`.

```bash
curl -s http://127.0.0.1:8000/api/models
```

```json
{
  "models": [
    {
      "name": "v1-5-pruned-emaonly.safetensors",
      "display_name": "v1 5 pruned emaonly",
      "family": "sd15",
      "supported": true,
      "reason": null,
      "size_bytes": 4265146304,
      "is_default": true
    }
  ],
  "default_model": "v1-5-pruned-emaonly.safetensors",
  "models_dir": "/home/Marcelo/projects/ShadowGenerator/engine/ComfyUI/models/checkpoints",
  "supported_families": ["sd15"]
}
```

## Gerações

### `POST /api/generations` → `202`

Cria uma geração enfileirada. Retorna `503` se o ComfyUI estiver offline ou se não houver checkpoint instalado; `422` para modelo desconhecido/não suportado ou campos inválidos.

```bash
curl -s -X POST http://127.0.0.1:8000/api/generations \
  -H 'Content-Type: application/json' \
  -d '{
    "prompt": "Crie um guerreiro medieval utilizando uma armadura dourada, segurando uma espada flamejante, em um cenário sombrio.",
    "negative_prompt": "baixa qualidade, borrado",
    "width": 512,
    "height": 512,
    "count": 1,
    "seed": 42,
    "steps": 20,
    "cfg": 7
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

```bash
curl -OJ http://127.0.0.1:8000/api/images/<id>/download
```

### `DELETE /api/images/{image_id}` → `204`

- Remove a imagem e seus arquivos. Se for a **última imagem** da geração, remove também a geração e publica `image.deleted` seguido de `generation.deleted` com o mesmo `image_ids`.
- Se a geração tiver outras imagens, mantém a geração e publica `image.deleted` seguido de `generation.updated`.
- `409` se a geração estiver ativa; `404` se a imagem não existir.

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
| `generation.progress` | `{"id", "status", "progress", "current_step", "current_image", "total_steps"}` |
| `generation.updated` | `{"generation": GenerationOut}` (mudança de status, imagem adicionada, cancelamento, falha, conclusão) |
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
  -d '{"prompt":"Um farol solitário em um mar revolto ao anoitecer","width":512,"height":512,"steps":20,"seed":77}' \
  | jq -r .id)

# 2. Consultar até concluir (ou usar o WebSocket /ws no navegador/cliente)
watch -n 1 "curl -s http://127.0.0.1:8000/api/generations/$ID | jq '{status,progress,current_step,images:[.images[].id]}'"

# 3. Baixar a primeira imagem (se quiser o arquivo como anexo)
IMG=$(curl -s http://127.0.0.1:8000/api/generations/$ID | jq -r '.images[0].id')
curl -OJ "http://127.0.0.1:8000/api/images/$IMG/download"
```
