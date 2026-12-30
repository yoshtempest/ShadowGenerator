Projeto: Gerador de Imagens com Inteligência Artificial 100% Local
Quero desenvolver uma aplicação web própria para geração de imagens utilizando inteligência artificial. O sistema deverá funcionar inteiramente no meu computador, sem depender de APIs pagas, serviços externos de geração de imagens ou assinaturas.

Sua responsabilidade será projetar, implementar, testar e documentar esse projeto, priorizando qualidade de código, organização, desempenho e facilidade de manutenção.

1. Hardware e ambiente
Considere as seguintes especificações:

Sistema operacional: Ubuntu 26.04.1 LTS.
GPU: NVIDIA GeForce GTX 1660.
VRAM: 6 GB.
Memória RAM: 16 GB.
Python instalado no sistema: 3.14.4.
Preferência por ferramentas gratuitas e de código aberto.
A aplicação deverá ser otimizada para esse hardware. Não presuma que modelos grandes possam ser executados normalmente nessa GPU.

Utilize ambientes virtuais e versões de dependências compatíveis. Não altere o Python global do sistema.

2. Objetivo principal
Desenvolver uma aplicação web na qual o usuário possa escrever uma descrição e receber uma imagem gerada por inteligência artificial.

Exemplo:

O usuário escreve:

"Crie um guerreiro medieval utilizando uma armadura dourada, segurando uma espada flamejante, em um cenário sombrio."

O sistema interpreta a solicitação, prepara os parâmetros necessários, executa a geração localmente e apresenta a imagem na interface.

O objetivo é oferecer o máximo possível de liberdade criativa, evitando filtros adicionais desnecessários que impeçam solicitações artísticas legítimas. Respeite as leis aplicáveis, as licenças dos modelos e as restrições técnicas e de segurança pertinentes.

3. Tecnologias recomendadas
Backend
Python.
FastAPI.
Pydantic.
SQLite.
WebSockets.
httpx.
Frontend
React.
TypeScript.
Vite.
CSS Modules.
Motor de geração
ComfyUI.
Stable Diffusion 1.5 como modelo inicial.
Suporte futuro a SDXL e modelos FLUX quantizados, quando viáveis.
Suporte a LoRAs e workflows personalizados.
O ComfyUI deverá ser responsável pela execução dos modelos e workflows. O backend FastAPI será responsável por controlar as solicitações e integrar o motor de geração com a interface web.

Não implemente um motor de difusão próprio se o ComfyUI já oferecer os recursos necessários.

4. Arquitetura
Organize o sistema em três partes independentes:

Frontend:

Receber prompts.
Apresentar configurações.
Exibir progresso das gerações.
Mostrar imagens geradas.
Administrar histórico e galeria.
Backend:

Receber solicitações.
Validar parâmetros.
Administrar fila de geração.
Comunicar-se com o ComfyUI.
Acompanhar o progresso.
Armazenar imagens e metadados.
Disponibilizar endpoints para o frontend.
Motor de geração:

Executar modelos localmente.
Processar workflows.
Gerar imagens.
Executar modificações e aprimoramentos.
A aplicação deverá funcionar sem conexão com a internet após a instalação dos modelos e das dependências necessárias.

5. Funcionalidades da primeira versão
Implemente inicialmente:

Campo de texto para descrição da imagem.
Botão para iniciar geração.
Indicador de progresso em tempo real.
Exibição da imagem gerada.
Download da imagem.
Histórico de gerações.
Exclusão de imagens.
Configuração de resolução.
Configuração de quantidade de imagens.
Configuração de Seed.
Configuração de Steps.
Configuração de CFG Scale.
Campo de Negative Prompt.
Seleção de modelos disponíveis.
As configurações avançadas devem ficar organizadas em uma seção expansível, mantendo a interface simples para usuários iniciantes.

6. Funcionalidades futuras
Prepare a arquitetura para receber posteriormente:

Image-to-Image.
Inpainting e Outpainting.
ControlNet.
IP-Adapter.
LoRAs.
Upscaling.
Remoção de fundo.
Geração com fundo transparente.
Biblioteca de modelos.
Gerenciamento de workflows.
Preservação da identidade visual de personagens.
Não implemente todas essas funcionalidades na primeira versão. Entretanto, evite decisões arquiteturais que dificultem sua implementação futura.