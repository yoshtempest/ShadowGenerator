"""Exceções de domínio traduzidas para respostas HTTP na camada de API."""

from __future__ import annotations


class ShadowError(Exception):
    """Erro base da aplicação com mensagem exibível ao usuário."""


class NotFoundError(ShadowError):
    """Recurso inexistente (HTTP 404)."""


class ConflictError(ShadowError):
    """Operação inválida para o estado atual do recurso (HTTP 409)."""


class InvalidParameterError(ShadowError):
    """Combinação de parâmetros inválida para o motor (HTTP 422)."""


class ModelNotInstalledError(ShadowError):
    """Nenhum checkpoint disponível na pasta de modelos (HTTP 503)."""


class UnknownModelError(ShadowError):
    """Modelo solicitado não existe na pasta de checkpoints (HTTP 422)."""


class UnsupportedModelError(ShadowError):
    """Família de modelo ainda não suportada pelos workflows atuais (HTTP 422)."""


class UnknownAssetError(ShadowError):
    """VAE, upscaler ou LoRA solicitado não existe na pasta do ComfyUI (HTTP 422)."""


class AssetNotInstalledError(ShadowError):
    """Recurso opcional solicitado não está instalado (HTTP 422)."""


class EngineError(ShadowError):
    """Erro genérico do motor de geração."""


class EngineUnavailableError(EngineError):
    """ComfyUI inacessível (HTTP 503)."""


class EngineGenerationError(EngineError):
    """O ComfyUI aceitou o trabalho, mas a execução falhou."""


class GenerationCancelledError(EngineError):
    """Geração interrompida a pedido do usuário."""
