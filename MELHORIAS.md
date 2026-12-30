# Plano de melhorias — qualidade visual das imagens

> Objetivo: elevar ao máximo a qualidade estética e técnica das imagens geradas no ShadowGenerator, mantendo o foco em **100% local, offline após instalação, GPU GTX 1660 com 6 GB de VRAM e sem reimplementar o motor de difusão** (tudo passa pelo ComfyUI).
>
> Este documento é uma lista priorizada de melhorias. Os itens **P0** são os de maior impacto por esforço e podem transformar o resultado atual; **P1** e **P2** consolidam a qualidade a longo prazo.

---

## 1. Diagnóstico: por que as imagens atuais estão ruins

O aplicativo funciona, mas hoje gera com o **checkpoint base original do Stable Diffusion 1.5** (`v1-5-pruned-emaonly.safetensors`) e com um fluxo mínimo de txt2img. Os principais fatores que puxam a qualidade para baixo são:

1. **Modelo base fraco:** o `v1-5-pruned-emaonly` é o checkpoint original de pesquisa, não um modelo ajustado para estética. Checkpoints derivados (finetunes) entregam salto enorme em anatomia, iluminação, textura e composição — e continuam cabendo em 6 GB por serem SD 1.5.
2. **Prompts em português:** o CLIP do SD 1.5 foi treinado majoritariamente em inglês. Os exemplos da interface e o prompt negativo padrão (`baixa qualidade, borrado…`) estão em português, então o modelo entende pouco ou interpreta de forma errada. O campo de prompt negativo começa **vazio** por padrão.
3. **Resolução e falta de upscale:** o padrão é 512×512 direto, sem **Hires fix**. SD 1.5 rende melhor perto de 512–768 px; tentar 1024×1024 direto costuma piorar anatomia e detalhes em vez de melhorar. O caminho correto é gerar na resolução nativa e fazer uma segunda passada de refinamento/upscale.
4. **Sem VAE dedicado:** o workflow usa apenas o VAE embutido no checkpoint. Trocar por um VAE melhor (`vae-ft-mse-840000-ema-pruned`) melhora cor, contraste e rostos, especialmente em finetunes antigos.
5. **Sem pós-processamento:** não há upscale com modelo (RealESRGAN/4x-UltraSharp), restauração de rostos/detalhes, correção de mãos ou pós-processamento leve.
6. **Sem controle fino de amostragem:** amostrador e agendador ficam fixos (`dpmpp_2m` + `karras`), sem escolha de `dpmpp_2m_sde`, `euler_ancestral` etc., sem Clip Skip e sem presets de qualidade.
7. **Sem recursos de direcionamento:** LoRA, ControlNet, img2img/inpainting e IP-Adapter ainda não existem; sem eles é difícil corrigir composição, estilo ou consistência de personagem.
8. **Prompt ruim é a regra:** prompts curtos/em português, sem estrutura (assunto + aparência + ambiente + iluminação + composição + estilo), sem prompt negativo eficaz e sem sugestões prontas em inglês.
9. **Sem comparação objetiva:** não há forma fácil de gerar variações com a mesma seed e comparar modelo/preset para escolher o melhor resultado.

---

## 2. P0 — Ganhos imediatos (fazer primeiro)

### 2.1 Trocar/adicionar checkpoints SD 1.5 ajustados

- [ ] Baixar e disponibilizar 2–3 checkpoints SD 1.5 reconhecidos, com licença verificada, além do base:
  - **DreamShaper 8** (Lykon) — versátil, fantasia, ilustração e retrato; ótimo ponto de partida para o exemplo do guerreiro.
  - **Realistic Vision V6.0 B1** ou **CyberRealistic** — fotorrealismo, retratos e iluminação.
  - **Deliberate v3/v5** — versátil e obediente a prompts.
  - **Anything V5** ou **MeinaMix** — ilustração/anime (opcional, se for o estilo desejado).
- [ ] Verificar a licença de cada checkpoint antes de recomendar/baixar (muitos usam CreativeML OpenRAIL-M, mas há variações).
- [ ] Adicionar pré-visualizações/descrição curta no seletor de modelos e marcar claramente o modelo recomendado.
- [ ] Ajustar o padrão para um finetune (ex.: DreamShaper 8) em vez do base, mantendo o base disponível.
- [ ] Criar script `scripts/download_models.sh` (ou evoluir `download_model.sh`) com catálogo curado, SHA-256, tamanho, licença e URL; nunca baixar sem verificar checksum.

> Impacto estimado: **o maior de toda a lista**. É o item que mais rapidamente muda a percepção de “péssimo” para “bom”.

### 2.2 Internacionalizar o prompt (inglês para o modelo, português na interface)

- [ ] Definir que o **texto enviado ao ComfyUI** seja em inglês; a interface continua em pt-BR.
- [ ] Traduzir os exemplos de prompt (`frontend/src/lib/constants.ts`) para inglês e exibir uma descrição em português ao lado, ou usar um prompt de exemplo em inglês diretamente.
- [ ] Traduzir o `DEFAULT_NEGATIVE_PROMPT` para inglês e **ativá-lo por padrão** (com opção de limpar/desligar). Sugestão base:
  `low quality, worst quality, lowres, blurry, out of focus, deformed, disfigured, bad anatomy, bad hands, extra fingers, fused fingers, missing fingers, extra limbs, watermark, text, signature, jpeg artifacts, worst quality, ugly`
  (evitar listas gigantes; ajustar por estilo).
- [ ] Adicionar aviso de janela de tokens: o CLIP do SD 1.5 funciona melhor com prompts concisos (até ~75 tokens). Mostrar um contador/estimativa e orientar a colocar o essencial no início.
- [ ] Oferecer tradução automática **offline** pt-BR → inglês:
  - Opção leve: `Argos Translate` (CTranslate2, CPU, modelos pequenos) para tradução literal de prompts curtos; cache local.
  - Opção de maior qualidade: pequeno LLM local em CPU (ex.: Qwen 1.5B/3B quantizado via `llama.cpp`) para traduzir e expandir o prompt em inglês estruturado; manter opcional e não ocupar VRAM junto com o ComfyUI.
  - Fallback garantido: **construtor de prompt** em pt-BR com campos (assunto, aparência, cenário, iluminação, estilo, câmera) que monta um prompt em inglês previsível, sem depender de tradução automática.
- [ ] Guardar no banco a versão original e a versão enviada ao motor (ou o prompt final em `Generation.prompt`) para reprodutibilidade.

> Impacto: **muito alto**. Prompts em inglês bem estruturados mudam drasticamente a aderência e a estética no SD 1.5.

### 2.3 Hires fix (segunda passada) no workflow padrão

- [ ] Criar workflow/etapa opcional de **Hires fix** para SD 1.5:
  1. Gerar em resolução nativa (ex.: 512×768 ou 512×512), 25–30 passos, CFG 6,5–7,5, `dpmpp_2m` ou `dpmpp_2m_sde` + `karras`.
  2. Escalar o latente (ex.: `LatentUpscaleBy` 1,5×–2×, `bislerp` ou equivalente) ou escalar a imagem decodificada.
  3. Segunda passada `KSampler` com `denoise` 0,35–0,50, 12–20 passos, CFG 6–7.
  4. Decodificar com VAE (tiled se necessário) e salvar.
- [ ] Para 6 GB: limitar a resolução final (ex.: até ~1,5–2 megapixels), usar VAE tiled quando disponível e avisar/limitar quando o usuário pedir algo grande demais.
- [ ] Expor controle simples na interface: **Qualidade / Hires** com opções `Rápida` (512 direto), `Padrão` (base + hires 1,5×), `Máxima` (base + hires 2× + upscale), ou toggle “Refinar em alta resolução”.
- [ ] Deixar claro no progresso que há duas fases (base → refino), ou pelo menos atualizar o total de passos/etapas.
- [ ] Manter compatibilidade: se o usuário pedir 1024×1024 direto, funcionar como hoje, mas avisar que o resultado tende a ser melhor com 512/768 + hires.

### 2.4 VAE dedicado e melhor codificação de texto

- [ ] Baixar e instalar `vae-ft-mse-840000-ema-pruned.safetensors` (~335 MB) em `models/vae`.
- [ ] Adicionar `VAELoader` ao workflow SD 1.5 e apontar `VAEDecode` para ele (fallback para o VAE do checkpoint se o arquivo não existir).
- [ ] Expor seleção de VAE no catálogo/interface (ou pelo menos detectar automaticamente um VAE dedicado quando presente), registrando no metadata da imagem qual VAE foi usado.
- [ ] Adicionar `CLIPSetLastLayer` (Clip Skip) como opção de preset/modelo: testar clip skip 1 e 2; modelos de anime costumam se beneficiar de 2, modelos gerais geralmente de 1. Registrar o valor usado.
- [ ] Validar que não há artefatos de VAE/precisão; manter cu130 e **não** usar `--force-fp16` (já causou imagens pretas/vazias nesta GPU). Se aparecerem NaN/cores estouradas, testar VAE em fp32 no ComfyUI.

### 2.5 Prompts e configurações padrão muito melhores

- [ ] Revisar os 4 exemplos atuais para versões em inglês bem estruturadas e testadas com o modelo recomendado, por exemplo:
  - **Guerreiro dourado:** `medieval warrior wearing ornate golden armor, holding a flaming sword, dark atmospheric background, dramatic cinematic lighting, volumetric fog, highly detailed, sharp focus, fantasy concept art, epic composition`
  - **Cidade neon:** `futuristic city at night in the rain, neon signs reflecting on wet asphalt, cinematic lighting, atmospheric haze, wide-angle street photography, highly detailed, sharp focus, 35mm film`
  - **Floresta mágica:** `enchanted forest at dawn, bioluminescent mushrooms, god rays between ancient trees, soft mist, lush detail, digital painting, fantasy illustration, cinematic composition`
  - **Retrato editorial:** `editorial portrait of an explorer in golden sand dunes, soft late afternoon light, realistic photography, 85mm lens, shallow depth of field, detailed skin texture, natural colors, sharp focus`
- [ ] Criar um **prompt base/estrutura recomendada** visível na interface:
  `[assunto e aparência], [ação/pose], [cenário], [iluminação], [estilo/câmera], [detalhes de qualidade]` — sem exagerar em “8k, ultra HD, masterpiece” (em SD 1.5 isso costuma deixar plástico/saturado).
- [ ] Adicionar **presets de estilo** (fotografia realista, fantasia épica, ilustração digital, anime, cinematográfico, concept art) que definem modelo, prompt negativo, sufixo de estilo, resolução, passos, CFG, amostrador e hires. Aplicados com um clique na interface.
- [ ] Padronizar resoluções recomendadas por preset:
  - retrato: 512×768 (base) → 768×1152 (hires 1,5×) ou 1024×1536 (hires 2×);
  - paisagem: 768×512 → 1152×768 ou 1536×1024;
  - quadrado: 512×512 → 768×768 ou 1024×1024.
- [ ] Adicionar “Gerar variações” com a mesma seed base (ex.: 2–4 imagens) para o usuário escolher a melhor; manter seed aplicada por imagem no metadata (já existe).
- [ ] Sugerir/auto-preencher prompt negativo por estilo, com possibilidade de editar.

### 2.6 Mais opções de amostragem na API e na UI

- [ ] Permitir escolher sampler e scheduler por geração (hoje vêm só de `SHADOW_DEFAULT_SAMPLER`/`SHADOW_DEFAULT_SCHEDULER`).
- [ ] Oferecer pelo menos: `dpmpp_2m` + `karras` (padrão), `dpmpp_2m_sde` + `karras`, `dpmpp_3m_sde` + `exponential`, `euler_ancestral` + `normal`, `heun` + `normal`.
- [ ] Testar e documentar recomendações por estilo; `dpmpp_2m_sde`/`3m_sde` costumam dar mais detalhe em SD 1.5, com custo de tempo.
- [ ] Persistir sampler/scheduler escolhidos em `Generation`/`GenerationRequest` e mostrar no histórico (a coluna já existe no banco; falta expor na requisição/UI).
- [ ] Validar valores contra a lista suportada pelo ComfyUI para não gerar erro genérico.

---

## 3. P1 — Melhorias estruturais de qualidade

### 3.1 Upscale de imagem com modelo dedicado

- [ ] Instalar upscalers em `engine/ComfyUI/models/upscale_models`:
  - `RealESRGAN_x4plus.pth` (fotografia/geral) e/ou `4x-UltraSharp.pth` (ilustração/fantasia); verificar licença.
- [ ] Adicionar etapa opcional de upscale no workflow (nós core `UpscaleModelLoader` + `ImageUpscaleWithModel` + `ImageScale`):
  - gerar em 512–768 → hires fix → upscale 2×/4× → reduzir para o tamanho final desejado (ex.: 1536×2048) com `lanczos`.
- [ ] Para 6 GB, usar tiling no upscaler/VAE e impor teto de saída (ex.: 2–3 megapixels) para evitar OOM.
- [ ] Salvar a imagem final em PNG preservando qualidade e registrar no metadata qual upscaler foi usado.

### 3.2 Restauração de rostos e detalhes

- [ ] Avaliar instalação de nós de pós-processamento no ComfyUI (ex.: `comfyui-impact-pack` com `FaceDetailer`, ou detector de rosto + segundo passe só no rosto).
- [ ] Fluxo sugerido: após gerar/upscalar, detectar rostos e aplicar inpaint local com denoise baixo (0,25–0,40), seed fixa, prompt do personagem, para corrigir olhos/bocas/mãos.
- [ ] Expor opção “Refinar rostos/detalhes” na UI (desligado por padrão em estilos onde não faz sentido).
- [ ] Cuidado com 6 GB e tempo: aplicar apenas em regiões detectadas, limitar tamanho e evitar carregar múltiplos modelos pesados simultaneamente.
- [ ] Não usar troca de rosto com pessoas reais (questões éticas/legais); focar em restauração do rosto gerado.
- [ ] Avaliar alternativas mais leves se o Impact Pack for pesado demais: pós-processamento local de nitidez/contraste (ex.: leve unsharp mask) feito após a geração, sem substituir o modelo de difusão.

### 3.3 LoRA (estilo, detalhes e personagens)

- [ ] Escanear `models/loras` no catálogo (`ModelCatalog` ou novo `LoraCatalog`), com nome, tamanho e ativação.
- [ ] Permitir 1–3 LoRAs por geração com `strength_model` e `strength_clip` separados, encadeando `LoraLoader` entre checkpoint e sampler/CLIP (ou `LoraLoaderModelOnly` quando fizer sentido).
- [ ] Injetar os nós de LoRA no `build_txt2img_sd15` (ou criar novo template quando houver LoRA) e registrar a lista exata no metadata da imagem/`Generation.params`.
- [ ] UI: seletor múltiplo com busca, forças ajustáveis (0–1,5), aviso de VRAM e presets de estilo que já incluem LoRA + modelo + prompt.
- [ ] Testar LoRAs SD 1.5 com licenças adequadas e documentar compatibilidade.

### 3.4 img2img e inpainting/outpainting para refinar resultados

- [ ] Implementar modo **img2img** (enviar imagem existente + força de denoise 0,2–0,7) para corrigir/estilizar uma geração ruim sem refazer do zero.
- [ ] Implementar **inpainting** com máscara para corrigir mãos, rostos, objetos e fundo mantendo o restante.
- [ ] Implementar **outpainting** para expandir a cena além do enquadramento.
- [ ] Adicionar upload seguro de imagem/máscara, armazenamento local e limpeza de arquivos temporários; novos templates em `backend/app/engine/workflows/` e campos em `GenerationSpec`/`GenerationRequest`/`Generation.params`.
- [ ] UI: botões “Usar como base” / “Corrigir com máscara” na Lightbox/Viewer.

### 3.5 ControlNet para composição e anatomia

- [ ] Suportar ControlNet SD 1.5 (canny, depth, openpose, lineart) com modelos em `models/controlnet`.
- [ ] Adicionar `ControlNetLoader` + aplicação no condicionamento positivo/negativo e força 0,5–1,2.
- [ ] UI: upload de imagem de controle, escolha do tipo, força e pré-processador (quando aplicável).
- [ ] Usos de maior impacto: pose correta de personagens, perspectiva de arquitetura/cenários, contornos de objetos, composição consistente.
- [ ] Atenção a VRAM: ControlNet SD 1.5 cabe em 6 GB, mas combine com resoluções moderadas e um ControlNet por vez por padrão.

### 3.6 Presets e biblioteca de modelos dentro do app

- [ ] Criar catálogo curado de modelos SD 1.5 (checkpoint + VAE + upscaler + LoRAs recomendadas) com:
  - nome, família, licença, tamanho, SHA-256, caso de uso (fotorrealismo, fantasia, anime, ilustração), configurações recomendadas;
  - download pelo app ou por script com verificação de checksum e progresso;
  - marcação “recomendado para 6 GB”.
- [ ] Tela “Modelos” com estado (instalado/não instalado), botão baixar/remover, leitura da licença e aviso de espaço em disco (~2 GB por checkpoint SD 1.5).
- [ ] Ao selecionar um modelo, aplicar automaticamente defaults recomendados (resolução, CFG, passos, sampler, clip skip, VAE, prompt negativo).
- [ ] Para SDXL/Flux quantizado (futuro): tratar como perfis separados com aviso de VRAM/velocidade; SDXL em 6 GB exige offload e é bem mais lento; Flux quantizado tende a ser inviável/pouco prático nessa GPU — não priorizar antes de esgotar SD 1.5 + hires + upscale + LoRA.

### 3.7 Prompt builder, tradução e assistência

- [ ] Construtor visual de prompt em pt-BR com campos que geram prompt em inglês (assunto, aparência, roupa/armadura, ação, cenário, iluminação, clima, estilo, câmera/lente, qualidade).
- [ ] Tradução automática offline (Argos Translate ou LLM pequeno em CPU) com botão “Traduzir para inglês” e pré-visualização do prompt final; nunca enviar prompt em português sem avisar.
- [ ] Exibir contagem aproximada de tokens do CLIP e avisar quando passar do limite útil (~75 tokens).
- [ ] Sugestões contextuais de estilo/iluminação/composição e “melhorar prompt” local opcional.
- [ ] Corrigir automaticamente erros comuns de digitação? Opcional; evitar mudar o significado sem o usuário ver.
- [ ] Salvar prompts favoritos/recentes localmente (localStorage ou tabela) para reutilização.

### 3.8 Metadados completos e reprodutibilidade

- [ ] Registrar em `Image.meta`/`Generation.params`: checkpoint (e hash), VAE, clip skip, sampler, scheduler, CFG, passos, seed, resolução base/final, denoise do hires, upscaler, LoRAs e forças, ControlNet/força, versão do workflow e prompt final em inglês.
- [ ] Exibir esses dados no Lightbox/Viewer e incluir na reutilização de parâmetros.
- [ ] Embutir metadados também no PNG (opcional) para que o arquivo baixado preserve as configurações.

### 3.9 Comparação e escolha de resultados

- [ ] Ação “Gerar variações” (mesmo prompt/seed base, 2–4 imagens) com visualização em grade/contato para escolher a melhor.
- [ ] Tela de comparação A/B de configurações: mesmo prompt + seed fixa em dois modelos/presets, lado a lado.
- [ ] Botão “Repetir com esta configuração” e “Gerar mais com seed fixa”.
- [ ] Página interna de benchmark (opcional para desenvolvedores) com matriz de prompts × modelos × presets, medindo tempo, VRAM e avaliação manual (1–5) para justificar defaults.

---

## 4. P2 — Avançado / exploração

- [ ] **IP-Adapter / referência de imagem:** usar imagem de referência para estilo/rosto/composição (avaliar VRAM e licenças dos modelos).
- [ ] **Preservação de identidade de personagem:** perfis com imagens de referência + LoRA/embedding + prompt-base + seed, com snapshot em `params` para reprodutibilidade.
- [ ] **Refiner / segunda passada inteligente:** refinar apenas regiões problemáticas ou fazer blend entre duas gerações (best-of).
- [ ] **Pós-processamento local leve:** correção de cor/contraste/nitidez, remoção de fundo com transparência (PNG/WebP alpha já preservado no storage), corte inteligente.
- [ ] **Workflows editáveis/versionados:** permitir grafos customizados do ComfyUI com validação, versão e seleção na UI; manter o registro atual como fallback.
- [ ] **SDXL / modelos maiores:** testar SDXL com offload em 6 GB apenas como perfil experimental e comparar custo/benefício; provavelmente lento demais para uso confortável. Priorizar SD 1.5 finetune + hires + upscale + LoRA.
- [ ] **Avaliação automática de qualidade (opcional):** heurísticas simples (nitidez, detecção de rosto, contraste) para sinalizar resultados ruins e sugerir regenerate — sem substituir a avaliação humana.
- [ ] **Pré-visualização em tempo real do latente** no progresso (impacto visual na UI, não na qualidade final).

---

## 5. Receita prática para testar já (com a versão atual)

Enquanto as melhorias de código não são implementadas, estes ajustes já devem melhorar bastante o que existe hoje:

1. **Traduza o prompt para inglês** e seja específico e visual. Para o exemplo original:
   ```text
   medieval warrior wearing ornate golden armor, holding a flaming sword, dark atmospheric background, dramatic cinematic lighting, volumetric fog, highly detailed, sharp focus, fantasy concept art, epic composition
   ```
2. **Preencha o prompt negativo em inglês** (clique no botão de sugestão e substitua o texto em português):
   ```text
   low quality, worst quality, lowres, blurry, out of focus, deformed, disfigured, bad anatomy, bad hands, extra fingers, fused fingers, missing fingers, extra limbs, watermark, text, signature, jpeg artifacts
   ```
3. **Use resolução nativa do SD 1.5:** 512×768 para retrato, 768×512 para paisagem ou 512×512 para quadrado. Evite 1024×1024 direto com o checkpoint base; prefira 768×768 no máximo.
4. **Configurações iniciais:** 25–30 passos, CFG 6,5–7,5, seed fixa para comparar; varie a seed depois de achar uma composição boa.
5. **Troque o checkpoint** por um finetune SD 1.5 (DreamShaper 8, Realistic Vision, CyberRealistic ou Deliberate) e recarregue o catálogo. Esse é o maior ganho isolado possível hoje.
6. **Aceite o limite do modelo base:** texto legível, mãos perfeitas, múltiplos personagens coerentes e fidelidade exata a referência não são pontos fortes do SD 1.5 base; para isso são necessários finetunes, hires fix, LoRA/ControlNet/Detailer ou SDXL.

---

## 6. Mapa de implementação no código atual

| Melhoria | Onde implementar |
| --- | --- |
| Checkpoint recomendado + scripts de download | `scripts/download_model.sh`, catálogo em `backend/app/services/models.py`, `frontend/src/lib/constants.ts` |
| Prompt/negativo em inglês + exemplos + presets | `frontend/src/lib/constants.ts`, `frontend/src/lib/form.ts`, `frontend/src/lib/validation.ts`, `frontend/src/components/Composer/` |
| Tradução offline / prompt builder | novo módulo em `backend/app/services/prompt.py` (ou Node/local no frontend) + endpoint/CLI opcional; UI no Composer |
| VAE, clip skip, sampler/scheduler na API | `backend/app/schemas.py`, `backend/app/constants.py`, `backend/app/db_models.py`, `backend/app/services/generation_queue.py`, `frontend/src/lib/form.ts`, `frontend/src/components/Composer/` |
| Hires fix / upscale / FaceDetailer | `backend/app/engine/workflows/sd15_txt2img.py` (ou novos templates), `backend/app/engine/base.py` (`GenerationSpec`), `backend/app/engine/comfy_engine.py` |
| Workflow com LoRA/ControlNet/img2img | novos módulos em `backend/app/engine/workflows/`, registro em `workflows/__init__.py` e `registry.py`; `SUPPORTED_MODES` em `constants.py` |
| Catálogo de VAEs/upscalers/LoRAs | `backend/app/services/models.py`, pastas em `engine/ComfyUI/models/`, API `/api/models` |
| Metadados e reutilização completos | `backend/app/schemas.py`, `db_models.py`, `ImageOut`, `frontend/src/types.ts`, `frontend/src/lib/form.ts`, Lightbox/Viewer |
| Presets de estilo e qualidade | `frontend/src/lib/constants.ts`, `Composer.tsx`, e defaults/presets no backend |
| Testes de workflow (grafo) | `backend/tests/test_workflows_models.py` (novos casos para VAE, hires, LoRA) e testes de validação no frontend |

---

## 7. Protocolo de teste e critérios de aceite

Para saber se a qualidade realmente melhorou, testar sempre com o mesmo conjunto fixo:

- **Prompts (4):**
  1. guerreiro medieval com armadura dourada e espada flamejante em cenário sombrio (o exemplo do usuário);
  2. retrato editorial de exploradora em dunas ao fim da tarde;
  3. floresta mágica bioluminescente ao amanhecer;
  4. cidade futurista neon sob chuva à noite.
- **Seeds fixas:** `42` e `12345` (pelo menos).
- **Configurações:** base 512×768/768×512/512×512, depois hires 1,5× e 2×; comparar modelo base vs finetune, VAE padrão vs VAE MSE, sampler padrão vs `dpmpp_2m_sde`.
- **Métricas a registrar:** tempo por imagem (frio/quente), pico de VRAM (se disponível via `nvidia-smi`), OOM, e nota manual de 1–5 para:
  - anatomia (mãos, rosto, proporções);
  - nitidez e nível de detalhe;
  - iluminação/cor/contraste;
  - aderência ao prompt e composição;
  - artefatos (texto, marca d'água, distorções, plástico/saturado).
- **Critério de sucesso mínimo:** em 8 de 10 gerações com preset recomendado, nota manual ≥ 4 em anatomia+nitidez+estética, sem OOM em resolução final 1024–1536 px no preset padrão e tempo aceitável na GTX 1660 (idealmente < 60–90 s por imagem quente para o preset padrão; medir e documentar).
- **Regressões:** manter testes automatizados do backend/frontend passando e adicionar testes para novos campos/grafo de workflow.

---

## 8. Checklist resumido (ordem sugerida)

- [ ] 1. Instalar 2–3 checkpoints SD 1.5 finetunes licenciados e trocar o padrão (P0)
- [ ] 2. Prompt/negativo em inglês por padrão + exemplos e presets em inglês (P0)
- [ ] 3. VAE `vae-ft-mse-840000-ema-pruned` + `VAELoader` no workflow (P0)
- [ ] 4. Hires fix com denoise 0,35–0,50 e limite de VRAM para 6 GB (P0)
- [ ] 5. Presets de qualidade/estilo e sampler/scheduler/clip skip na UI/API (P0)
- [ ] 6. Upscaler RealESRGAN/4x-UltraSharp opcional com tiling (P1)
- [ ] 7. FaceDetailer/refino local de rostos e detalhes (P1)
- [ ] 8. Suporte a LoRA + catálogo de modelos/VAE/upscaler com download verificado (P1)
- [ ] 9. Tradução offline/prompt builder em pt-BR → inglês (P1)
- [ ] 10. img2img/inpainting e ControlNet para corrigir/direcionar resultados (P1/P2)
- [ ] 11. Metadados completos, comparação A/B, variações e benchmark interno (P1)
- [ ] 12. Avaliar SDXL/Flux quantizado somente depois de esgotar SD 1.5 (P2)

---

## 9. Riscos e cuidados

- **Licenças:** cada checkpoint, VAE, upscaler, LoRA e nó customizado tem licença própria; registrar origem/licença no catálogo e não embutir pesos no repositório.
- **VRAM de 6 GB:** medir sempre; hires/upscale/ControlNet/Detailer aumentam consumo. Preferir tiling, limites de megapixels e um recurso pesado por vez.
- **Compatibilidade:** manter ComfyUI fixado (`v0.50.0`) e PyTorch `cu130`; não usar `--force-fp16` (já gerou imagens ruins nesta GPU); testar mudanças de precisão/VAE com imagens de controle.
- **Nós customizados:** instalar apenas de fontes confiáveis, fixar versão/commit e verificar manutenção; eles executam código localmente.
- **Offline:** tradução, catálogo e downloads devem funcionar localmente; downloads só na instalação/gerenciamento explícito, com checksum.
- **Sem filtro de conteúdo:** as melhorias de qualidade não alteram as responsabilidades legais/éticas sobre o conteúdo gerado; manter avisos e respeitar a licença CreativeML OpenRAIL-M.
