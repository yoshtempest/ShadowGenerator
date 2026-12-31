# Melhorias de Qualidade Visual (rumo a nitidez real HD / 1080p+)

> Contexto: após as melhorias de estabilidade e desempenho (perfil `low` para GTX 1660 SUPER 6 GB VRAM / 8 GB RAM, `VAEDecodeTiled`, padrões 20+12 passos, `--reserve-vram 0.5` e `--disable-pinned-memory`), a geração ficou estável e rápida (≤ 1 minuto). Porém, o resultado visual ainda aparenta **~540p** (texturas macias, micro-detalhes suaves e rostos menos definidos em planos abertos).
>
> Este documento diagnostica **por que** isso acontece no pipeline atual e lista as melhorias mais eficazes para dar um salto real de nitidez e qualidade — preservando a meta de **≤ 1 minuto** e **sem travar o PC**.

---

## 1. Diagnóstico: por que a imagem ainda parece “~540p”

1. **Hires fix em espaço latente (`LatentUpscale` com `bislerp`) + `denoise = 0.45`**
   - Hoje o workflow ([sd15_txt2img.py](backend/app/engine/workflows/sd15_txt2img.py)) amplia o tensor latente (`64×64 → 96×96`) por interpolação matemática (`LatentUpscale`) antes da 2ª passada.
   - No Stable Diffusion 1.5, ampliar latentes por interpolação gera **borramento estrutural**. Para recuperar nitidez em `LatentUpscale`, costuma ser necessário `denoise` de `0,55–0,65` (o que altera demais a composição). Com `denoise = 0,45`, o resultado fica limpo na composição, porém **macio/suave (~540p visual)** mesmo saindo em `768×768` ou `768×1152`.
2. **Falta de um upscaler 2× rápido (hoje só existe `RealESRGAN_x4plus.pth`, que é 4×)**
   - O `RealESRGAN_x4plus.pth` amplia **4×** para depois reduzir via Lanczos. Isso gera tensores intermediários gigantes (ex.: `3072×3072`) e adiciona ~1–2 minutos, desencorajando o uso no dia a dia. Sem upscale, `768×768` visto em monitor Full HD aparenta baixa resolução.
3. **Limitação nativa do SD 1.5 (treinado em 512×512)**
   - Mesmo com Hires fix, a arquitetura SD 1.5 tem teto natural de micro-textura, anatomia, mãos, olhos e iluminação complexa em comparação a arquiteturas nativas de **1024×1024** (como **SDXL**).
4. **Rostos pequenos sem segunda passada localizada**
   - Em cenas de corpo inteiro ou plano médio, o rosto ocupa ~48–80 px na passada base. Sem um refino focado no rosto (**FaceDetailer**), olhos e boca perdem definição e puxam a percepção da imagem inteira para baixo.
5. **Recursos gratuitos do próprio ComfyUI v0.50.0 ainda não utilizados**
   - O ComfyUI já instalado possui nós nativos de melhoria de nitidez, contraste e coerência (`FreeU_V2`, `PerturbedAttentionGuidance`, `RescaleCFG`, `CFGZeroStar`) que ainda não estão conectados no workflow.
6. **Sem embeddings negativos nem LoRAs de detalhe instalados**
   - A pasta `models/loras/` está vazia e ainda não há suporte a `models/embeddings/`. No SD 1.5, embeddings negativos compactos liberam a janela de 75 tokens do CLIP para detalhes positivos, e LoRAs de micro-detalhe melhoram muito texturas a custo ~0 s.

---

## 2. Melhorias P0 — Maior salto visual mantendo ≤ 1 minuto (prioridade máxima)

### 2.1. Trocar o Hires fix de espaço latente para **Pixel-Space Hires Fix** (com upscaler 2× leve)
- **O que muda no workflow:** em vez de `KSampler → LatentUpscale(bislerp) → KSampler`, fazer:
  `KSampler (base 512×512)` → `VAEDecode` → `ImageUpscaleWithModel` (modelo **2×** rápido) → `ImageScale` (para `768×768` ou `768×1152` em Lanczos) → `VAEEncodeTiled` → `KSampler` (refino com `denoise = 0,32–0,40` e `10–12` passos) → `VAEDecodeTiled`.
- **Por que resolve o “efeito 540p”:** o upscaler neural já cria bordas nítidas e texturas reais antes da 2ª passada; o 2º KSampler então apenas refina micro-detalhes mantendo 100% da composição original.
- **Custo estimado (GTX 1660 SUPER):** apenas **+5 a +12 s** usando um upscaler 2× leve (total continua em **~45–60 s** em `512×512 → 768×768`!).
- **Segurança de memória:** usa `VAEEncodeTiled` + `VAEDecodeTiled` (já suportados nativamente no ComfyUI v0.50.0). Manter `LatentUpscale` como fallback automático caso nenhum upscaler esteja instalado.

### 2.2. Botão **“Aprimorar para HD (Upscale 2×)”** sob demanda na imagem já pronta
- **Problema atual:** escolher upscale antes de gerar desperdiça 1–2 minutos em seeds que talvez você descarte.
- **Melhoria:** adicionar rota `POST /api/images/{id}/upscale` (com fator `2×` e opção de leve refino de difusão opcional, `denoise 0,25–0,32`) e botão **“Aprimorar HD”** no Viewer e no Lightbox.
- **Fluxo ideal em ≤ 1 minuto:**
  1. Gere rápido em **Rápida** (~18–25 s) ou **Padrão** (~45 s) até aprovar a composição.
  2. Clique em **“Aprimorar HD”** na imagem escolhida → entrega `1536×1536` ou `1024×1536` com nitidez real em **~10–20 s**!
- **Impacto na RAM/VRAM:** baixo, pois roda isoladamente sem precisar refazer a 1ª passada.

### 2.3. Catálogo de upscalers 2× rápidos e especializados por estilo
- Adicionar ao `./scripts/download_models.sh` (com verificação SHA-256) e ao `ModelCatalog` modelos muito mais rápidos e nítidos que o `RealESRGAN_x4plus.pth` genérico:
  - **Fotografia / geral (2× rápido):** `RealESRGAN_x2plus.pth` ou `2xNomosUni_esrgan_multijpg.pth` (evita o intermediário 4× gigante e reduz tempo/RAM drasticamente).
  - **Arte digital / fantasia / ilustrações:** `4x-UltraSharp.pth` ou `4x_NMKD-Siax_200k.pth` (muito mais nitidez de borda e textura que o Real-ESRGAN padrão, que tende a “alisar” pintura).
  - **Anime:** `RealESRGAN_x4plus_anime_6B.pth` (~17 MB, arquitetura 6 blocos — **3× a 4× mais rápido** e preserva traço/line art limpo sem borrões).
- Seleção automática sugerida por estilo (ex.: estilo `anime` sugere `anime_6B`; `realistic` sugere `x2plus`; `fantasy`/`digital_art` sugere `UltraSharp`).

### 2.4. Ativar nós nativos de nitidez do ComfyUI v0.50.0 (custo quase zero!)
Todos os nós abaixo **já existem** em `engine/ComfyUI/comfy_extras/` sem instalar nenhum plugin externo:
- **`FreeU_V2`** (`nodes_freelunch.py`): realça detalhes de alta frequência, textura e contraste no SD 1.5 com **0 segundos extras** e **0 MB extras de VRAM** (valores seguros para SD 1.5: `b1=1.3, b2=1.4, s1=0.9, s2=0.2` ou preset conservador `b1=1.1, b2=1.2, s1=0.9, s2=0.2`).
- **`PerturbedAttentionGuidance` (PAG)** (`nodes_pag.py`, `scale=1.5–3.0`): melhora definição de estruturas, foco e coerência anatômica sem precisar subir o CFG (evitando cores estouradas). Custo baixo (~10–15% no sampler).
- **`RescaleCFG`** (`nodes_model_advanced.py`, `multiplier=0.7`) ou **`CFGZeroStar`** (`nodes_cfg.py`): evita aparência lavada/queimada e melhora alcance dinâmico e nitidez de micro-contraste.
- Expor no Composer como um controle simples (**“Realce de detalhes (FreeU / PAG)”** ligado por padrão no modo suave) para o usuário não precisar lidar com parâmetros internos complexos.

---

## 3. Melhorias P1 — Salto para qualidade real 1080p (arquitetura, rostos e micro-detalhes)

### 3.1. Suporte a **SDXL Lightning / Hyper-SDXL (4–8 passos em 1024×1024 nativo)**
- **Por que é o maior salto absoluto de qualidade:** SDXL gera nativamente em **1024×1024**, **832×1216** (retrato) e **1216×832** (paisagem) — mais que o triplo da área nativa do SD 1.5, com iluminação, composição, mãos e texturas em outro patamar visual.
- **Cabe em 6 GB VRAM / 8 GB RAM e ≤ 1 minuto?** **Sim**, com os cuidados certos:
  - Usar variantes destiladas de **4 a 8 passos** (ex.: `Juggernaut XL Lightning`, `RealVisXL V4.0 Lightning`, ou SDXL fp16 + LoRA `Hyper-SDXL-8steps-CFG-lora` / `SDXL-Lightning-4step`).
  - Rodar ComfyUI com `--fp16-unet` + DynamicVRAM + `VAEDecodeTiled` + `--disable-pinned-memory` (e `--reserve-vram 0.5`).
  - **Tempo esperado na GTX 1660 SUPER:** 6–8 passos em `1024×1024` levam cerca de **~25–45 segundos**!
- **O que precisa no ShadowGenerator:**
  - Novo template de workflow `backend/app/engine/workflows/sdxl_txt2img.py` (com `CLIPTextEncodeSDXL` / `EmptyLatentImage` 1024×1024 e `VAEDecodeTiled` obrigatório).
  - Liberar `ModelFamily.SDXL` em `SUPPORTED_MODEL_FAMILIES` com perfil dedicado de passos (`4–8` para Lightning/Hyper, CFG `1.5–2.5` para Lightning ou `5–7` para SDXL normal) e bloqueio automático de Hires/upscale simultâneo no perfil `low`.
  - **Atenção na GTX 1660:** SDXL VAE em fp16 dá NaN/imagem preta — usar sempre VAE SDXL fp32 ou `sdxl-vae-fp16-fix.safetensors`!

### 3.2. **FaceDetailer / ADetailer** automático para rostos e olhos
- **Por que transforma a percepção de resolução:** o olho humano julga a nitidez de uma imagem primeiro pelos rostos/olhos. Mesmo em `768×1152`, um rosto em plano médio fica com ~70 px e parece borrado.
- **Como funciona:** detectar rostos com detector leve (`YOLOv8n-face` ou `MediaPipe` / `InsightFace` CPU — < 50 MB), recortar com margem, rodar inpaint em `512×512` (10–12 passos, `denoise 0,35–0,42`, mesmo checkpoint/prompt) e recompor com máscara suavizada.
- **Custo estimado:** **+8 a +15 s** por imagem com rosto detectado; **0 s** se não houver rosto ou se estiver desativado.
- Pode ser um toggle simples no Composer (**“Refinar rostos”**) e também uma ação sob demanda no Viewer (`POST /api/images/{id}/detail-faces`).

### 3.3. LoRAs de micro-detalhe + Embeddings Negativos (Textual Inversion)
- **Suporte a `models/embeddings/`:** escanear embeddings instalados e permitir ativá-los com um clique (ex.: `FastNegativeV2`, `EasyNegative`, `bad-hands-5`). Um único token `embedding:FastNegativeV2` substitui 30+ palavras negativas, reduzindo artefatos e melhorando nitidez.
- **LoRA de detalhe curado** (ex.: `add_detail` / `Detail Tweaker` para SD 1.5, ~36–144 MB, força padrão `0,5–0,7`): adiciona nitidez de tecidos, pele, cabelo e arquitetura com **custo de tempo praticamente zero**.
- Incluir opção no `./scripts/download_models.sh` para baixar um pacote opcional de “qualidade extra” (upscaler 2× + anime_6B + embedding negativo).

### 3.4. LoRAs aceleradores no SD 1.5 (**Hyper-SD 8-steps** ou **LCM / DMD2**)
- Com um LoRA acelerador de 8 passos (ex.: `Hyper-SD15-8steps-CFG-lora`), a 1ª passada cai de 20 para **8 passos** (~8–10 s) e a 2ª passada pixel-space cai para **6 passos** (~12–15 s).
- **Resultado:** sobra tempo dentro da meta de **≤ 1 minuto** para rodar **1ª passada + Pixel-Space Hires 1,5× + FaceDetailer + Upscale 2×** entregando **1536×1536** nítido em ~35–50 segundos!

---

## 4. Melhorias P2 — Acabamento fino, fluxo iterativo e controle artístico

### 4.1. `img2img` e **Refino guiado** (Variação / Melhorar imagem existente)
- Permitir enviar qualquer imagem da galeria para `img2img` (com `denoise` ajustável `0,25–0,65`) para corrigir pequenos defeitos, aumentar detalhes ou mudar iluminação sem perder a composição aprovada.

### 4.2. Pós-processamento sutil de acabamento (nitidez controlada + contraste)
- Após o `ImageScale` (Lanczos), aplicar opcionalmente um **Unsharp Mask muito sutil** (ex.: raio `0,8–1,2`, intensidade `20–35%` via Pillow no `ImageStorage` ou nó no ComfyUI) apenas para compensar a leve maciez da redução, sem criar halos artificiais.
- Avaliar **Detail Daemon** / ajuste de sigma (injeção controlada de detalhe nos passos intermediários do KSampler) para melhorar micro-texturas em pele, metal e folhagem.

### 4.3. Checkpoints especializados por categoria no catálogo curado
- Hoje o catálogo tem `DreamShaper 8` (geral/fantasia) e `Realistic Vision V6.0` (fotorrealismo), ambos excelentes, mas há ganho visual visível oferecendo recomendações opcionais em fp16 (~2 GB):
  - **Anime de alta nitidez (SD 1.5):** ex. `MeinaMix` ou `Counterfeit-V3.0` (line art muito mais nítido que DreamShaper no estilo anime).
  - **Fotorrealismo / Geral em 1024px (SDXL Lightning):** quando o suporte SDXL (item 3.1) for implementado.

### 4.4. Remoção de fundo real (`RMBG` / `BiRefNet` / `rembg`)
- Para pedidos que precisam de fundo transparente (ícones, sprites, personagens recortados), gerar sobre fundo limpo e oferecer botão **“Remover fundo (PNG transparente)”** pós-geração. O `ImageStorage` já preserva canal alfa no PNG original!

### 4.5. Melhorias de visualização e prompt na interface
- **Qualidade das miniaturas da Galeria:** hoje `thumbnail_size = 512` e `thumbnail_quality = 82` (WebP). Aumentar para `640 px` e qualidade `88` deixa a galeria visivelmente mais nítida sem impacto relevante em disco/RAM.
- **Comparador Antes/Depois (slider):** ao usar “Aprimorar HD” ou “Refinar rostos”, permitir arrastar um divisor para comparar a imagem base com a versão aprimorada.
- **Suporte explícito a pesos de prompt `(termo:1.2)` e tradução offline opcional (pt-BR → inglês):** ajuda a manter o prompt conciso dentro dos 75 tokens ideais do CLIP com termos fotográficos/artísticos mais eficazes.
- **Validar `--fp16-unet` no perfil `low`:** testar visualmente `SHADOW_COMFYUI_FP16_UNET=1 ./scripts/start.sh` na GTX 1660 SUPER; se não houver artefatos/imagens pretas, ativá-lo por padrão reduz a VRAM do UNet pela metade (~3,2 GB → ~1,6 GB) e acelera a difusão em ~20–35%, liberando margem para resoluções maiores dentro de 1 minuto.

---

## 5. Comparativo de impacto visual × custo (GTX 1660 SUPER 6 GB / 8 GB RAM)

| Melhoria | Ganho visual (percepção de resolução) | Tempo extra estimado | Risco RAM/VRAM | Prioridade |
| --- | --- | --- | --- | --- |
| **Pixel-Space Hires Fix** (com upscaler 2× leve) | **Muito alto** (elimina borrão do `LatentUpscale`) | +5 a +12 s | Baixo (com `VAEEncodeTiled`/`VAEDecodeTiled`) | **P0** |
| **Botão “Aprimorar HD (2×)” sob demanda** | **Muito alto** (`768px → 1536px` só nas aprovadas) | +10 a +20 s (sob demanda) | Baixo | **P0** |
| **Upscalers 2× rápidos / `anime_6B` / `UltraSharp`** | **Alto** (mais nitidez e 3–4× mais rápido) | Reduz tempo atual | Reduz RAM/VRAM | **P0** |
| **Nós nativos `FreeU_V2` + `PAG` + `RescaleCFG`** | **Médio-alto** (mais micro-contraste e foco) | 0 s (`FreeU`/`RescaleCFG`) a +3 s (`PAG`) | Zero | **P0** |
| **Validar e ativar `--fp16-unet`** | Indireto (permite mais resolução em ≤ 1 min) | **-20% a -35% mais rápido** | **Reduz ~1,5 GB VRAM** | **P0** |
| **SDXL Lightning / Hyper-SDXL (4–8 passos)** | **Transformador** (`1024×1024` nativo) | ~25–45 s total | Médio (requer fp16-unet + VAE fp16-fix + tiled) | **P1** |
| **FaceDetailer (refino de rostos/olhos)** | **Muito alto** em retratos/personagens | +8 a +15 s | Baixo | **P1** |
| **Embeddings negativos + LoRA de detalhe** | **Médio-alto** (textura, mãos, menos artefatos) | ~0 s | Zero | **P1** |
| **Hyper-SD 8-steps LoRA no SD 1.5** | Permite Hires + Upscale + Face em < 45 s | **-50% no tempo de difusão** | Baixo | **P1** |
| **`img2img`, Unsharp sutil, `RMBG`, Galeria 640px** | **Médio** (acabamento e controle fino) | 0 s a +10 s | Baixo | **P2** |

---

## 6. Roadmap sugerido (em 3 ondas seguras)

### Onda 1 — Salto imediato de nitidez no SD 1.5 (rápido e baixo risco)
1. Adicionar upscaler 2× leve (`RealESRGAN_x2plus.pth`) e `RealESRGAN_x4plus_anime_6B.pth` / `4x-UltraSharp.pth` no `download_models.sh` e `ModelCatalog`.
2. Trocar o Hires fix padrão de `LatentUpscale` para **Pixel-Space Hires Fix** (`VAEDecode → ImageUpscaleWithModel → ImageScale → VAEEncodeTiled → KSampler` com `denoise 0,35`).
3. Integrar **`FreeU_V2`** e **`RescaleCFG`** (nós nativos do ComfyUI v0.50.0) com toggle “Realce de detalhes”.
4. Criar endpoint `POST /api/images/{id}/upscale` + botão **“Aprimorar HD (2×)”** no Viewer/Lightbox.

### Onda 2 — Qualidade real 1080p em ≤ 1 minuto
5. Validar visualmente `--fp16-unet` na GTX 1660 SUPER e habilitar no perfil `low` se aprovado.
6. Implementar suporte a **SDXL Lightning / Hyper-SDXL** (`sdxl_txt2img.py`, 4–8 passos em `1024×1024` / `832×1216`, `sdxl-vae-fp16-fix` + `VAEDecodeTiled`).
7. Adicionar **FaceDetailer** (toggle no Composer + ação sob demanda no Viewer).
8. Adicionar suporte a **Embeddings negativos** (`models/embeddings/`) e pacote opcional de LoRA de detalhe.

### Onda 3 — Fluxo profissional de refino
9. Implementar **`img2img`** (reutilizar imagem como base com denoise configurável).
10. Adicionar **remoção de fundo real** (`PNG` transparente pós-geração), comparador Antes/Depois e miniaturas WebP `640px` (qualidade 88).

> **Status de implementação (31/12/2026):**
> - **Onda 1 (concluída):** Pixel-Space Hires Fix (`sd15_txt2img@4` com `VAEEncodeTiled` + fallback latente), nós nativos `FreeU_V2` + `RescaleCFG` + `PerturbedAttentionGuidance` (`detail_enhance`), botão/endpoint **Aprimorar HD (2×)** (`POST /api/images/{id}/upscale`), seleção automática de upscaler por estilo e catálogo SHA-256 atualizado (`realesrgan_x2` e `realesrgan_anime` em `download_models.sh`).
> - **Onda 2 (parcialmente concluída):** suporte completo a **SDXL / SDXL Lightning** (`sdxl_txt2img@1` com `CLIPTextEncodeSDXL`, `VAEDecodeTiled` obrigatório e proteção de VAE/perfil `low`) e suporte a **Embeddings negativos** (`models/embeddings/` + chips clicáveis). *Pendentes:* FaceDetailer dedicado (requer detector de rosto adicional) e teste visual opt-in de `--fp16-unet`.
> - **Onda 3 (parcialmente concluída):** modo **`img2img`** (`sd15_img2img@1` / `sdxl_img2img`), nitidez final sutil (`UnsharpMask`), comparador **Antes / Depois** interativo no Viewer e miniaturas WebP `640px` (qualidade 88). *Pendente:* remoção de fundo (`RMBG`/`BiRefNet`).
