# Melhorias de desempenho, uso de GPU/RAM e estabilidade

> Contexto: na geração de 31/12/2026 12:13 (job `c6fa961d-08b0-4d83-a213-43ad39f08e30`), o progresso chegou a **100%**, a interface alternou entre **“Motor offline”** e **“Motor reconectado”** e a imagem não foi entregue; o job foi cancelado às 12:22 após **518,55 s** (8 min 38 s) no ComfyUI. Houve ainda travamento/estresse severo do PC. Este documento lista o diagnóstico e as melhorias recomendadas, em ordem de prioridade.

---

## 1. Evidências do incidente

### Configuração usada no job
- Modelo: `DreamShaper_8_pruned.safetensors`
- Base: **512×768**
- **60 passos** de amostragem, **CFG 20**
- **Hires 2×** → difusão em **1024×1536**, com **30 passos** e denoise 0,45
- **Upscale 2×** com Real-ESRGAN → saída planejada **1360×2048** (2,78 MP)
- Estilo `anime` aplicado pelo servidor + prompt já contendo `anime key visual, clean line art...` (sufixo duplicado)
- Prompt gigante (>1.000 caracteres), com muitos termos redundantes (`4K resolution`, `masterpiece`, etc.)

### O que os logs mostraram
- 1ª passada (60 passos em 512×768): **54 s** (~1,1 it/s), normal.
- 2ª passada (30 passos em 1024×1536): **3 min 51 s** (~7,6 s/it), muito lenta para a GTX 1660 SUPER 6 GB.
- Depois dela: `AutoencoderKL` carregado e **nenhum `Prompt executed`** até o usuário cancelar. O tempo total foi dominado pela 2ª passada e pela decodificação VAE sob pressão de memória.
- Estado no banco: `status = cancelled`, `progress = 100`, `current_step = 90/90`, `completed_at = 12:22:22`, **sem imagem salva**.
- Memória do sistema durante o job: **7,9 GB de RAM total**, apenas **~100–150 MB livres**, **~925 MB de swap em uso**; ComfyUI com **~3,7 GB RSS**.
- GPU: 6 GB de VRAM; gerações anteriores de Hires 1,5× chegaram a ~5,1–5,7 GB de pico.
- Não foi encontrado registro de OOM no `dmesg`/`journal` acessível; o quadro é de **exaustão de RAM + swap + GPU**, que pode travar o desktop e deixar o ComfyUI sem responder aos health checks.

### Por que apareceu “100%” sem imagem
O `progress` atual mede **apenas os passos de difusão**:

```text
total_steps = (steps + hires_steps) * count
```

Ao terminar 60 + 30 passos, `progress` vira 100%, mas ainda faltam **VAE decode, upscale e gravação do PNG**. O status continua `running`; a imagem só existe depois de `storage.save`. Para o usuário, parece travado em 100%.

### Por que apareceu “Motor offline / reconectado”
O backend consulta `GET /api/system_stats` no ComfyUI a cada **5 s** com timeout de **2 s** (`engine_monitor_interval_seconds`, `engine_health_timeout_seconds`). Uma única resposta lenta durante a saturação de RAM/CPU gera `online=false`, publica `engine.status` e dispara o toast **“Motor de geração offline”**. Na consulta seguinte, o ComfyUI responde e dispara **“Motor reconectado”**. Ou seja, é um **falso offline** causado por timeout curto e sem histerese.

---

## 2. Melhorias P0 (corrigir primeiro)

### 2.1. Detecção de saúde tolerante a carga
- Aumentar `engine_health_timeout_seconds` de 2 s para **8–10 s**.
- Exigir **2–3 falhas consecutivas** antes de marcar o motor como offline (histerese) e aplicar **grace period** de 15–30 s após iniciar uma geração.
- Evitar checks concorrentes/sobrepostos (single-flight/lock) e aumentar o intervalo para **10 s** durante job ativo.
- Enquanto houver job `running` e o processo do ComfyUI estiver vivo, exibir estado **“Motor ocupado — gerando”**, não “offline”.
- Só notificar “offline” se o ComfyUI continuar inacessível por **>20–30 s**; suprimir o toast de “reconectado” quando o offline foi falso e durou poucos segundos.
- Separar claramente no frontend: **WebSocket do backend caiu** vs. **ComfyUI não respondeu**; hoje os dois usam mensagens parecidas.

### 2.2. Progresso por etapas e 100% só ao salvar
- Dividir o progresso em estágios visíveis:
  1. `Difusão base` (0–50%);
  2. `Hires fix` (50–90%);
  3. `Decodificando VAE` (90–96%);
  4. `Upscale` (96–99%);
  5. `Salvando imagem` (99–100%).
- **Nunca** publicar `progress = 100` antes de `storage.save` concluir; limitar a barra a **99%** até o status `completed` e a imagem estar disponível em `/api/images`.
- Publicar eventos de estágio (`generation.stage`) e exibir “Decodificando/upscale… pode levar alguns minutos” no Viewer/Composer.
- Em cancelamento, mostrar `cancelada` e limpar a barra (não deixar 100% com aparência de sucesso).

### 2.3. Limites rígidos para o perfil 6 GB VRAM / 8 GB RAM
Os campos hoje validam cada um isoladamente (`steps` até 60, `hires_steps` até 60, difusão até 1,8 MP, saída até 4,19 MP). Isso permite combinações inviáveis como a do incidente.

Sugestões de limites (perfil conservador detectado automaticamente; pode haver override explícito):
- **Orçamento total de passos:** máximo **60** (`steps + hires_steps`), com aviso acima de 45; padrão 20 + 12.
- **Passos base:** padrão **20** (máx. 35 no perfil 6 GB).
- **Passos de Hires:** padrão **12** (máx. 15 no perfil 6 GB).
- **CFG:** padrão 7; avisar acima de **9** e bloquear acima de **12** (CFG 20 degrada a imagem e não melhora detalhe).
- **Hires:** máximo **1,5×** por padrão quando a base for ≥512×768; 2× apenas se a base for ≤512×512 ou com confirmação de custo.
- **Upscale:** não permitir `Hires 2× + upscale 2×` em retrato 512×768; limitar saída a **~2 MP** (ex.: 1536×1536 ou 1152×1536) no perfil 6 GB, em vez de 4,19 MP.
- **Difusão:** máximo **1,3–1,5 MP** no perfil 6 GB (ex.: 1024×1280), não 1,8 MP.
- Exibir **estimativa de tempo/pico de VRAM/RAM** antes de gerar e bloquear/confirmar quando o custo estimado passar de 2–3 minutos.

### 2.4. VAE tiled e pós-processamento seguro
- Ativar explicitamente **VAE tiled** (`VAEDecodeTiled`, tile 512, overlap 64) para difusão acima de ~0,8 MP ou quando RAM livre < 2 GB; hoje o grafo usa `VAEDecode` normal e o pico de RAM/VRAM na decodificação é grande.
- Considerar `VAEEncodeTiled` caso Hires por imagem seja adicionado no futuro.
- No upscale, manter tiles menores (ex.: 256–512) e limite de saída; evitar gerar intermediário 4× gigante quando o destino final é ~2 MP (preferir modelo **Real-ESRGAN x2** ou recorte/tile antes de reduzir).
- Liberar tensores intermediários e garantir que cancelar um job aborte também o pós-processamento, não só o KSampler.

### 2.5. Watchdog de job e recuperação de falhas
- Timeout máximo configurável por imagem (ex.: **5–8 min** no perfil 6 GB) e detecção de “sem progresso por X segundos”; ao estourar, interromper o ComfyUI, marcar `failed` com mensagem amigável (“tempo limite/OOM; reduza resolução, passos ou hires”) e liberar a fila.
- Ao iniciar o backend, recuperar jobs `running` órfãos como `failed`/`interrompida` (o `_recover` já trata parte disso; validar que cobre todos os casos e que não fica `running` com 100%).
- No `stop.sh`/`dev.sh`, encerrar também filhos e evitar deixar job ativo no banco.
- Capturar OOM de VRAM/RAM do ComfyUI e transformar em erro acionável, sem reiniciar o motor em loop.

### 2.6. Frontend mais claro durante jobs longos
- Mostrar **etapa atual + tempo decorrido + estimativa**, não só porcentagem.
- Desabilitar (ou avisar) novo envio enquanto houver job ativo; permitir cancelar com feedback imediato.
- Toasts de motor com **deduplicação/cooldown** e sem alternância a cada 5 s.
- Se a imagem já existir no histórico após reconexão, carregá-la automaticamente (o `resync` já ajuda; validar o caso de job cancelado/interrompido).

---

## 3. Melhorias P1 (desempenho e consumo)

### 3.1. Presets e padrões mais leves
- **Rápida:** 512×512, 20 passos, sem Hires, sem upscale (~15–25 s).
- **Padrão:** 512×768 (ou 768×512), 20 passos + Hires 1,5× com **12 passos** e denoise **0,4–0,45** (~60–90 s).
- **Máxima:** Hires 1,5× + upscale 2×, sem dobrar passos; avisar que leva ~3–4 min e não é recomendada para uso frequente em 6 GB.
- Trocar o `hires_steps` padrão de 15 para 12 e o `steps` padrão de 25 para 20; manter `dpmpp_2m` + `karras` como padrão (é o mais previsível).
- Fazer o preset **Máxima** impossibilitar combinações extremas (60 passos + 30 hires + 2× hires + upscale 2×).

### 3.2. Aproveitar melhor a GPU e reduzir recargas
- Evitar recarregar checkpoint/VAE a cada geração quando o modelo não mudou (o ComfyUI já faz cache; conferir se o VAE `auto` está mudando entre jobs e forçando reload).
- Avaliar `--fp16-unet` (e, com cautela, `--fp16-text-enc`) no `start.sh`/`start_engine.sh`: reduz o UNet de ~3,2 GB fp32 para ~1,6 GB. **Não usar `--force-fp16`** (já causou imagens pretas nesta GPU); validar com imagens de controle. Não usar `--fp16-vae` sem teste (também pode gerar imagens pretas).
- Testar `--reserve-vram 0.5` (ou 0,75) para reservar VRAM ao desktop e evitar congelamento do sistema.
- Avaliar `--cache-none` somente em modo “baixa RAM”; ele reduz RAM/VRAM, mas reexecuta nós e deixa a geração mais lenta. Medir antes de ativar por padrão.
- Usar checkpoints já em fp16 quando disponíveis (Realistic Vision já é fp16; avaliar variante fp16 do DreamShaper ou outro finetune).
- Fixar uma única geração por vez (já existe) e não enfileirar várias imagens com Hires/upscale no perfil 6 GB.

### 3.3. Qualidade sem exagerar no custo
- CFG alto (20) não aumenta detalhe; manter 6–8 para a maioria dos prompts.
- Limpar o prompt antes de enviar: remover termos vazios (`4K`, `8K`, `masterpiece`, `ultra-detailed` repetidos), limitar a ~75 tokens úteis do CLIP e **não duplicar sufixo de estilo** quando o texto já contém os mesmos termos (ex.: `anime key visual` duas vezes).
- No estilo `anime`, evitar pedir `completely transparent background` no SD 1.5 (o modelo não gera transparência real e isso pode virar fundo branco/artefato); usar prompt de fundo simples e remoção de fundo depois, se necessário.
- Preferir Hires 1,5× com denoise 0,4–0,45 em vez de Hires 2×; 2× só para casos específicos.

### 3.4. Medição e transparência
- Registrar no job: tempo por etapa (base, hires, VAE, upscale, save), pico de VRAM/RAM, se houve swap, e motivo de cancelamento/falha.
- Exibir esses tempos no Viewer ou em um painel de diagnóstico simples.
- Adicionar teste/benchmark automatizado (script opcional) com 512×512 e 512×768 para acompanhar regressões de tempo e memória.

---

## 4. Melhorias P2 (sistema e prevenção)

### 4.1. RAM/swap do host (hoje ~8 GB de RAM e 2 GB de swap)
- Aumentar swap ou criar **zram** (ex.: 4–8 GB) e reduzir `vm.swappiness` para ~10–20; com 8 GB de RAM, 2 GB de swap é pouco para ComfyUI + navegador.
- Fechar abas/programas pesados durante gerações grandes; o Vite/Node e o navegador também consomem RAM.
- Considerar `systemd-oomd`/`earlyoom` para matar o processo menos crítico antes de travar o desktop (preferir matar o ComfyUI a travar a sessão inteira).
- No `start.sh`, detectar RAM total (<12 GB) e VRAM (≤6 GB) e ativar automaticamente o **perfil conservador**, avisando o usuário.

### 4.2. Scripts e operação
- Adicionar opção `SHADOW_LOW_MEMORY=1` (ou perfil `balanced`/`low`) que ajusta flags do ComfyUI e limites da API/presets.
- Documentar no README/INSTALAÇÃO o “perfil 6 GB + 8 GB RAM” com limites e tempos esperados.
- Corrigir os `GET /health` 404 repetidos nos logs (o frontend/algum cliente chama `/health` em vez de `/api/health`); ruído desnecessário que dificulta diagnóstico.
- No `dev.sh`, separar logs e garantir que o ComfyUI iniciado pelo script seja encerrado corretamente em Ctrl+C (já existe cleanup; validar em crash).

---

## 5. Critérios de aceite sugeridos

- [ ] Nenhum toast de “Motor offline” durante geração normal (mesmo com 100% de CPU/RAM por alguns segundos).
- [ ] Um job só mostra **100%** quando a imagem está salva e retornada pela API.
- [ ] O job do incidente (60+30 passos, Hires 2×, upscale 2×) é bloqueado ou convertido em aviso com estimativa > 5 min no perfil 6 GB.
- [ ] Geração padrão 512×768 + Hires 1,5× (20+12 passos) conclui em **≤ 90–120 s** e sem swap excessivo.
- [ ] Geração 512×512 + 20 passos sem Hires conclui em **≤ 30 s**.
- [ ] Pico de RAM do ComfyUI + navegador não zera a RAM livre do sistema; nenhum congelamento do desktop em 3 gerações seguidas.
- [ ] Cancelar durante base, Hires, VAE ou upscale libera a fila em ≤ 5 s e marca `cancelled`.
- [ ] Testes existentes (`./scripts/run_tests.sh`) continuam passando e novos testes cobrem limites combinados, progresso por etapa e histerese do monitor de saúde.

---

## 6. Resumo executivo

1. **Não foi o prompt negativo** nem um bug isolado de WebSocket: foi uma combinação de configuração extrema (60+30 passos, CFG 20, Hires 2× em 1024×1536, upscale 2×) com **8 GB de RAM**, VAE decode sem tiling e monitor de saúde com timeout de 2 s sem histerese.
2. O “100%” engana porque só mede passos de difusão; a imagem só é entregue após VAE + upscale + save.
3. Prioridade imediata: **histerese no health check**, **progresso por estágios**, **limites combinados para 6 GB/8 GB**, **VAE tiled** e **watchdog com timeout**.
4. Para acelerar e aliviar a GPU: reduzir padrões (20+12 passos), evitar Hires 2× + upscale 2×, avaliar `--fp16-unet` e `--reserve-vram`, e aumentar swap/zram do host.

> Nenhuma alteração de código foi feita neste documento; ele é a lista de melhorias para implementação e validação posteriores.
