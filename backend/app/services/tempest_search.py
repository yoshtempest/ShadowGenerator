"""Integração com o motor de busca e LLM da Tempest-AI (ai.buscar.app.br).

Quando o usuário solicita um personagem, objeto, lugar ou estilo específico que o
checkpoint local não conhece bem (ex.: "Goku of Dragon Ball anime"), este serviço:
  1. Busca na web via ``GET /api/searxng/search`` (SearXNG da Tempest-AI).
  2. Opcionalmente extrai texto principal via ``POST /api/extract`` quando os
     trechos iniciais forem curtos.
  3. Sintetiza as características visuais concretas (cabelo, roupas, cores,
     acessórios, estilo artístico) em um prompt conciso em inglês (<= ~65 tokens
     CLIP) via ``POST /api/openai/v1/chat/completions`` (com fallback determinístico
     caso o LLM esteja desligado ou indisponível).
"""

from __future__ import annotations

import json
import logging
import re
import time
from dataclasses import dataclass, field
from typing import Any

import httpx

from app.config import Settings
from app.exceptions import ShadowError

logger = logging.getLogger(__name__)

MAX_CACHE_ENTRIES = 64
CACHE_TTL_SECONDS = 900.0  # 15 minutos
MAX_SOURCES = 4
MIN_SNIPPET_CHARS_BEFORE_EXTRACT = 320

_SYSTEM_VISUAL_PROMPT = (
    "You are an expert Stable Diffusion visual prompt writer. "
    "Given a user request and web search context about the subject, "
    "produce a JSON object with exactly two keys:\n"
    '  "prompt": a concise, vivid English Stable Diffusion visual description '
    "(max 55 words, comma-separated concrete visual traits: hair, eyes, clothing colors, "
    "iconic accessories, pose, art style, lighting; NO markdown, NO lore/biography, NO dates).\n"
    '  "summary": a short 1-sentence summary in Portuguese (pt-BR) explaining the visual '
    "traits found for the subject.\n"
    "Preserve the user's intent, action, setting, and style, while adding concrete visual "
    "details from the web context so the image generator renders the subject accurately."
)


class TempestNotConfiguredError(ShadowError):
    """Chave de API da Tempest-AI não configurada (HTTP 503)."""


class TempestSearchError(ShadowError):
    """Falha na comunicação com a Tempest-AI (HTTP 502/503)."""


@dataclass(frozen=True)
class ResearchSource:
    title: str
    url: str
    snippet: str = ""


@dataclass(frozen=True)
class ResearchResult:
    original_prompt: str
    enriched_prompt: str
    summary: str
    query: str
    sources: tuple[ResearchSource, ...] = ()
    used_llm: bool = False
    used_extract: bool = False
    cached: bool = False
    extra: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "original_prompt": self.original_prompt,
            "enriched_prompt": self.enriched_prompt,
            "summary": self.summary,
            "query": self.query,
            "sources": [
                {"title": s.title, "url": s.url, "snippet": s.snippet} for s in self.sources
            ],
            "used_llm": self.used_llm,
            "used_extract": self.used_extract,
            "cached": self.cached,
        }


def build_visual_search_query(prompt: str) -> str:
    """Monta uma query focada em aparência visual a partir do prompt do usuário."""
    cleaned = re.sub(r"\s+", " ", (prompt or "").strip())
    if not cleaned:
        return ""
    # Mantém os primeiros termos relevantes (evita mandar prompts gigantes ao SearXNG).
    trimmed = cleaned[:140].strip(" ,.;")
    lowered = trimmed.lower()
    if any(word in lowered for word in ("appearance", "character design", "visual", "aparência")):
        return trimmed
    return f"{trimmed} appearance visual design"


def _clean_text(text: str, max_len: int = 320) -> str:
    collapsed = re.sub(r"\s+", " ", (text or "")).strip()
    if len(collapsed) <= max_len:
        return collapsed
    return collapsed[: max_len - 1].rsplit(" ", 1)[0].rstrip(" ,.;:") + "…"


def _fallback_enrich_prompt(
    original_prompt: str, sources: list[ResearchSource], extracted_text: str
) -> tuple[str, str]:
    """Enriquecimento determinístico quando o LLM da Tempest-AI não está disponível."""
    combined = " ".join(
        [extracted_text, *(f"{s.title}. {s.snippet}" for s in sources)]
    ).strip()
    if not combined:
        return original_prompt, "Nenhum detalhe visual adicional encontrado na busca."

    # Seleciona frases curtas com pistas visuais concretas (cores, cabelo, roupa, estilo).
    visual_hints = re.compile(
        r"\b(hair|eyes|wear(?:s|ing)?|outfit|armor|gi|suit|jacket|cape|robe|dress|hat|"
        r"sword|weapon|color|black|white|orange|blue|red|gold|green|purple|silver|yellow|"
        r"spiky|tall|muscular|horns|wings|mask|glasses|scar|anime|manga|robot|car|"
        r"cabelo|olhos|roupa|armadura|cor|azul|laranja|preto|branco|vermelho|dourado)\b",
        re.IGNORECASE,
    )
    sentences = re.split(r"(?<=[.!?])\s+", re.sub(r"\s+", " ", combined))
    picked: list[str] = []
    for sentence in sentences:
        text = sentence.strip()
        if 20 <= len(text) <= 220 and visual_hints.search(text):
            picked.append(text.rstrip("."))
            if len(picked) >= 2:
                break
    if not picked and sources:
        picked = [_clean_text(sources[0].snippet or sources[0].title, 160).rstrip("….")]

    visual_note = _clean_text(", ".join(picked), 220)
    if visual_note:
        enriched = f"{original_prompt.rstrip(' ,')}, {visual_note}"
        summary = f"Referência visual encontrada via Tempest-AI: {_clean_text(visual_note, 180)}"
    else:
        enriched = original_prompt
        summary = "Busca realizada via Tempest-AI sem pistas visuais adicionais."
    return enriched[:1800], summary


def _parse_llm_json(raw_content: str) -> tuple[str | None, str | None]:
    text = (raw_content or "").strip()
    if not text:
        return None, None
    # Remove eventuais blocos ```json ... ```
    if text.startswith("```"):
        text = re.sub(r"^```[a-zA-Z]*\s*", "", text)
        text = re.sub(r"\s*```$", "", text)
    try:
        parsed = json.loads(text)
    except ValueError:
        match = re.search(r"\{.*\}", text, re.DOTALL)
        if not match:
            return None, None
        try:
            parsed = json.loads(match.group(0))
        except ValueError:
            return None, None
    if not isinstance(parsed, dict):
        return None, None
    prompt_val = parsed.get("prompt")
    summary_val = parsed.get("summary")
    prompt_str = (
        str(prompt_val).strip()
        if isinstance(prompt_val, str) and prompt_val.strip()
        else None
    )
    summary_str = (
        str(summary_val).strip() if isinstance(summary_val, str) and summary_val.strip() else None
    )
    return prompt_str, summary_str


class TempestSearchService:
    """Cliente assíncrono para busca web, extração e síntese visual na Tempest-AI."""

    def __init__(
        self,
        settings: Settings,
        *,
        http_transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.settings = settings
        self._http_transport = http_transport
        self._http: httpx.AsyncClient | None = None
        self._cache: dict[tuple[str, str], tuple[float, ResearchResult]] = {}

    @property
    def configured(self) -> bool:
        return bool((self.settings.tempest_api_key or "").strip())

    @property
    def base_url(self) -> str:
        return self.settings.tempest_url.rstrip("/")

    async def close(self) -> None:
        if self._http is not None:
            await self._http.aclose()
            self._http = None

    def _ensure_http(self) -> httpx.AsyncClient:
        if self._http is None or self._http.is_closed:
            timeout = httpx.Timeout(self.settings.tempest_timeout_seconds, connect=6.0)
            self._http = httpx.AsyncClient(
                base_url=self.base_url,
                timeout=timeout,
                transport=self._http_transport,
            )
        return self._http

    def _auth_headers(self) -> dict[str, str]:
        api_key = (self.settings.tempest_api_key or "").strip()
        if not api_key:
            raise TempestNotConfiguredError(
                "A busca web Tempest-AI não está configurada. "
                "Defina SHADOW_TEMPEST_API_KEY no arquivo .env e reinicie o backend."
            )
        return {"Authorization": f"Bearer {api_key}"}

    def _get_cached(self, key: tuple[str, str]) -> ResearchResult | None:
        entry = self._cache.get(key)
        if entry is None:
            return None
        ts, result = entry
        if time.monotonic() - ts > CACHE_TTL_SECONDS:
            self._cache.pop(key, None)
            return None
        return ResearchResult(
            original_prompt=result.original_prompt,
            enriched_prompt=result.enriched_prompt,
            summary=result.summary,
            query=result.query,
            sources=result.sources,
            used_llm=result.used_llm,
            used_extract=result.used_extract,
            cached=True,
        )

    def _store_cache(self, key: tuple[str, str], result: ResearchResult) -> None:
        self._cache[key] = (time.monotonic(), result)
        while len(self._cache) > MAX_CACHE_ENTRIES:
            self._cache.pop(next(iter(self._cache)))

    async def search_searxng(
        self, query: str, *, language: str | None = None
    ) -> tuple[list[ResearchSource], list[str]]:
        """Consulta GET /api/searxng/search?format=json na Tempest-AI."""
        headers = self._auth_headers()
        http = self._ensure_http()
        params: dict[str, Any] = {
            "q": query,
            "format": "json",
            "categories": "general",
            "safesearch": "1",
        }
        lang = (language or self.settings.tempest_search_language or "").strip()
        if lang:
            params["language"] = lang

        try:
            response = await http.get("/api/searxng/search", params=params, headers=headers)
        except httpx.HTTPError as exc:
            raise TempestSearchError(
                f"Não foi possível conectar à Tempest-AI em {self.base_url}: {exc}"
            ) from exc

        if response.status_code == 401:
            raise TempestSearchError(
                "Chave de API da Tempest-AI inválida, revogada ou expirada (HTTP 401). "
                "Verifique SHADOW_TEMPEST_API_KEY no .env."
            )
        if response.status_code == 404:
            raise TempestSearchError(
                "O motor de busca SearXNG está desativado no servidor Tempest-AI (HTTP 404)."
            )
        if response.status_code >= 400:
            raise TempestSearchError(
                f"A busca na Tempest-AI falhou com HTTP {response.status_code}."
            )

        try:
            payload = response.json()
        except ValueError as exc:
            raise TempestSearchError(
                "Resposta JSON inválida recebida da Tempest-AI (/api/searxng/search)."
            ) from exc

        sources: list[ResearchSource] = []
        seen_urls: set[str] = set()
        for item in payload.get("results") or []:
            if not isinstance(item, dict):
                continue
            url = str(item.get("url") or "").strip()
            title = str(item.get("title") or "").strip()
            content = str(item.get("content") or item.get("snippet") or "").strip()
            if not url or url in seen_urls:
                continue
            seen_urls.add(url)
            sources.append(
                ResearchSource(
                    title=_clean_text(title or url, 140),
                    url=url,
                    snippet=_clean_text(content, 260),
                )
            )
            if len(sources) >= MAX_SOURCES:
                break

        infobox_texts: list[str] = []
        for box in payload.get("infoboxes") or []:
            if not isinstance(box, dict):
                continue
            content = str(box.get("content") or "").strip()
            if content:
                infobox_texts.append(_clean_text(content, 400))

        return sources, infobox_texts

    async def extract_urls(self, urls: list[str], *, max_chars: int = 2200) -> str:
        """Consulta POST /api/extract na Tempest-AI (best-effort)."""
        if not urls:
            return ""
        headers = self._auth_headers()
        http = self._ensure_http()
        try:
            response = await http.post(
                "/api/extract",
                json={"urls": urls[:2], "max_chars": max_chars},
                headers=headers,
            )
            if response.status_code != 200:
                return ""
            payload = response.json()
        except (httpx.HTTPError, ValueError):
            logger.debug("Extração de páginas na Tempest-AI falhou; seguindo com snippets.")
            return ""

        chunks: list[str] = []
        for item in payload.get("results") or []:
            if isinstance(item, dict) and item.get("ok") and item.get("text"):
                chunks.append(_clean_text(str(item["text"]), max_chars))
        return "\n".join(chunks)

    async def synthesize_visual_prompt(
        self,
        original_prompt: str,
        *,
        style: str,
        context: str,
    ) -> tuple[str | None, str | None]:
        """Usa POST /api/openai/v1/chat/completions da Tempest-AI para gerar prompt visual."""
        headers = self._auth_headers()
        http = self._ensure_http()
        style_hint = f"Desired style preset: {style}\n" if style and style != "none" else ""
        user_msg = (
            f"User image request: {original_prompt}\n"
            f"{style_hint}"
            f"Web research context:\n{context[:3500]}\n\n"
            'Return ONLY valid JSON: {"prompt": "...", "summary": "..."}'
        )
        body: dict[str, Any] = {
            "model": self.settings.tempest_llm_model or "default",
            "messages": [
                {"role": "system", "content": _SYSTEM_VISUAL_PROMPT},
                {"role": "user", "content": user_msg},
            ],
            "temperature": 0.3,
            "max_tokens": 280,
            "response_format": {"type": "json_object"},
            "reasoning_effort": "low",
        }
        try:
            response = await http.post(
                "/api/openai/v1/chat/completions",
                json=body,
                headers=headers,
            )
            if response.status_code != 200:
                logger.debug(
                    "LLM da Tempest-AI respondeu HTTP %s; usando fallback de snippets.",
                    response.status_code,
                )
                return None, None
            payload = response.json()
        except (httpx.HTTPError, ValueError) as exc:
            logger.debug("LLM da Tempest-AI indisponível (%s); usando fallback.", exc)
            return None, None

        choices = payload.get("choices") or []
        if not choices or not isinstance(choices[0], dict):
            return None, None
        message = choices[0].get("message") or {}
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str):
            return None, None
        return _parse_llm_json(content)

    async def research_prompt(
        self,
        prompt: str,
        *,
        style: str = "none",
        language: str | None = None,
    ) -> ResearchResult:
        """Pesquisa o assunto na Tempest-AI e devolve um prompt visual enriquecido."""
        cleaned_prompt = (prompt or "").strip()
        if not cleaned_prompt:
            raise TempestSearchError("Informe um prompt antes de pesquisar na web.")

        cache_key = (cleaned_prompt.lower(), (style or "none").lower())
        cached = self._get_cached(cache_key)
        if cached is not None:
            return cached

        query = build_visual_search_query(cleaned_prompt)
        sources, infobox_texts = await self.search_searxng(query, language=language)

        snippet_blob = "\n".join(
            [*infobox_texts, *(f"{s.title}: {s.snippet}" for s in sources if s.snippet)]
        ).strip()

        extracted_text = ""
        used_extract = False
        if (
            self.settings.tempest_use_extract
            and len(snippet_blob) < MIN_SNIPPET_CHARS_BEFORE_EXTRACT
            and sources
        ):
            extracted_text = await self.extract_urls([s.url for s in sources[:2]])
            used_extract = bool(extracted_text)

        full_context = "\n".join(part for part in (snippet_blob, extracted_text) if part).strip()

        enriched_prompt: str | None = None
        summary: str | None = None
        used_llm = False
        if self.settings.tempest_use_llm and full_context:
            enriched_prompt, summary = await self.synthesize_visual_prompt(
                cleaned_prompt, style=style, context=full_context
            )
            used_llm = bool(enriched_prompt)

        if not enriched_prompt:
            enriched_prompt, fallback_summary = _fallback_enrich_prompt(
                cleaned_prompt, sources, extracted_text
            )
            if not summary:
                summary = fallback_summary

        result = ResearchResult(
            original_prompt=cleaned_prompt,
            enriched_prompt=enriched_prompt[:1900],
            summary=summary or "Referência visual pesquisada na web via Tempest-AI.",
            query=query,
            sources=tuple(sources),
            used_llm=used_llm,
            used_extract=used_extract,
            cached=False,
        )
        self._store_cache(cache_key, result)
        return result
