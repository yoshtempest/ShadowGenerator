"""Bot local e determinístico do chat criativo (sem LLM externo obrigatório).

O bot mantém o contexto da conversa em ``Conversation.state`` e interpreta
comandos comuns em português e inglês (nova cena, adicionar/remover detalhe,
trocar elemento, variação, desfazer e ajuda). O prompt efetivo é composto de
forma incremental para que o usuário não precise repetir a descrição inteira.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field
from typing import Any

from app.constants import MAX_CHAT_MESSAGE_LENGTH, MAX_CHAT_STATE_PROMPTS, MAX_PROMPT_LENGTH

DEFAULT_CONVERSATION_TITLE = "Novo chat"
MAX_EFFECTIVE_PROMPT = max(200, MAX_PROMPT_LENGTH - 200)

_STOPWORDS = frozenset(
    {
        "a",
        "o",
        "as",
        "os",
        "um",
        "uma",
        "uns",
        "umas",
        "de",
        "do",
        "da",
        "dos",
        "das",
        "no",
        "na",
        "nos",
        "nas",
        "em",
        "com",
        "sem",
        "e",
        "ou",
        "para",
        "por",
        "que",
        "the",
        "an",
        "of",
        "in",
        "on",
        "with",
        "without",
        "and",
        "or",
        "to",
        "for",
        "from",
        "at",
        "by",
    }
)

# Tradução leve de vocabulário visual frequente (pt-BR -> inglês). Não é um
# tradutor geral: preserva palavras desconhecidas e prioriza termos que o CLIP
# do SD 1.5 reconhece bem. O bot continua 100% local.
_PT_VISUAL_WORDS: dict[str, str] = {
    # artigos / conectivos úteis
    "um": "a",
    "uma": "a",
    "uns": "some",
    "umas": "some",
    "com": "with",
    "sem": "without",
    "e": "and",
    "de": "of",
    "em": "in",
    "para": "for",
    # pessoas / personagens
    "homem": "man",
    "mulher": "woman",
    "menino": "boy",
    "menina": "girl",
    "crianca": "child",
    "bebe": "baby",
    "idoso": "old man",
    "idosa": "old woman",
    "guerreiro": "warrior",
    "guerreira": "warrior woman",
    "cavaleiro": "knight",
    "rainha": "queen",
    "rei": "king",
    "princesa": "princess",
    "principe": "prince",
    "mago": "wizard",
    "maga": "witch",
    "bruxa": "witch",
    "fada": "fairy",
    "soldado": "soldier",
    "cientista": "scientist",
    "astronauta": "astronaut",
    "pirata": "pirate",
    "ninja": "ninja",
    "samurai": "samurai",
    "robo": "robot",
    "androide": "android",
    "alienigena": "alien",
    "monstro": "monster",
    "fantasma": "ghost",
    "esqueleto": "skeleton",
    "demonio": "demon",
    "anjo": "angel",
    "dragao": "dragon",
    # animais
    "gato": "cat",
    "gata": "cat",
    "gatinho": "kitten",
    "cachorro": "dog",
    "cao": "dog",
    "cachorra": "dog",
    "filhote": "puppy",
    "lobo": "wolf",
    "raposa": "fox",
    "urso": "bear",
    "leao": "lion",
    "leoa": "lioness",
    "tigre": "tiger",
    "pantera": "panther",
    "cavalo": "horse",
    "corcel": "horse",
    "passaro": "bird",
    "ave": "bird",
    "coruja": "owl",
    "aguia": "eagle",
    "corvo": "raven",
    "borboleta": "butterfly",
    "abelha": "bee",
    "aranha": "spider",
    "serpente": "snake",
    "cobra": "snake",
    "peixe": "fish",
    "tubarao": "shark",
    "baleia": "whale",
    "polvo": "octopus",
    "dinossauro": "dinosaur",
    "coelho": "rabbit",
    "macaco": "monkey",
    "elefante": "elephant",
    "panda": "panda",
    "pinguim": "penguin",
    "capivara": "capybara",
    "galinha": "chicken",
    "vaca": "cow",
    "porco": "pig",
    "ovelha": "sheep",
    "inseto": "insect",
    # lugares / natureza
    "cidade": "city",
    "metropole": "metropolis",
    "vila": "village",
    "aldeia": "village",
    "castelo": "castle",
    "palacio": "palace",
    "torre": "tower",
    "farol": "lighthouse",
    "penhasco": "cliff",
    "rochedo": "cliff",
    "ponte": "bridge",
    "rua": "street",
    "estrada": "road",
    "floresta": "forest",
    "mata": "forest",
    "bosque": "woods",
    "selva": "jungle",
    "jardim": "garden",
    "parque": "park",
    "praia": "beach",
    "costa": "coast",
    "mar": "sea",
    "oceano": "ocean",
    "onda": "wave",
    "lago": "lake",
    "rio": "river",
    "cachoeira": "waterfall",
    "montanha": "mountain",
    "montanhas": "mountains",
    "vale": "valley",
    "deserto": "desert",
    "ilha": "island",
    "caverna": "cave",
    "gruta": "cave",
    "templo": "temple",
    "igreja": "church",
    "casa": "house",
    "cabana": "cabin",
    "quarto": "bedroom",
    "sala": "living room",
    "cozinha": "kitchen",
    "escritorio": "office",
    "laboratorio": "laboratory",
    "nave": "spaceship",
    "espaco": "space",
    "galaxia": "galaxy",
    "planeta": "planet",
    "terra": "earth",
    "lua": "moon",
    "sol": "sun",
    "ceu": "sky",
    "nuvem": "cloud",
    "nuvens": "clouds",
    "estrela": "star",
    "estrelas": "stars",
    "noite": "night",
    "dia": "day",
    "amanhecer": "sunrise",
    "nascer": "sunrise",
    "entardecer": "sunset",
    "madrugada": "dawn",
    "chuva": "rain",
    "chovendo": "raining",
    "tempestade": "storm",
    "trovoada": "thunderstorm",
    "neve": "snow",
    "nevando": "snowing",
    "gelo": "ice",
    "frio": "cold",
    "nevoa": "fog",
    "neblina": "mist",
    "fumaca": "smoke",
    "fogo": "fire",
    "chama": "flame",
    "chamas": "flames",
    "agua": "water",
    "folha": "leaf",
    "folhas": "leaves",
    "flor": "flower",
    "flores": "flowers",
    "arvore": "tree",
    "arvores": "trees",
    "grama": "grass",
    "pedra": "stone",
    "pedras": "stones",
    "rocha": "rock",
    "areia": "sand",
    "duna": "dune",
    "dunas": "dunes",
    # objetos / vestuário / armas
    "chapeu": "hat",
    "oculos": "glasses",
    "mascara": "mask",
    "coroa": "crown",
    "capacete": "helmet",
    "elmo": "helmet",
    "armadura": "armor",
    "escudo": "shield",
    "espada": "sword",
    "espadas": "swords",
    "adaga": "dagger",
    "machado": "axe",
    "arco": "bow",
    "flecha": "arrow",
    "lanca": "spear",
    "cajado": "staff",
    "pistola": "pistol",
    "espingarda": "shotgun",
    "rifle": "rifle",
    "arma": "weapon",
    "armas": "weapons",
    "vestido": "dress",
    "saia": "skirt",
    "camisa": "shirt",
    "camiseta": "t-shirt",
    "jaqueta": "jacket",
    "casaco": "coat",
    "manto": "cloak",
    "capa": "cape",
    "calca": "pants",
    "shorts": "shorts",
    "sapato": "shoes",
    "botas": "boots",
    "bota": "boot",
    "luvas": "gloves",
    "luva": "glove",
    "cinto": "belt",
    "bolsa": "bag",
    "mochila": "backpack",
    "livro": "book",
    "livros": "books",
    "carta": "letter",
    "mapa": "map",
    "bussola": "compass",
    "relogio": "watch",
    "colar": "necklace",
    "anel": "ring",
    "brinco": "earring",
    "joia": "jewel",
    "joias": "jewels",
    "carro": "car",
    "moto": "motorcycle",
    "bicicleta": "bicycle",
    "trem": "train",
    "aviao": "airplane",
    "barco": "boat",
    "navio": "ship",
    "lanterna": "lantern",
    "vela": "candle",
    "espelho": "mirror",
    "guarda": "umbrella",
    "guarda-chuva": "umbrella",
    "instrumento": "instrument",
    "violao": "guitar",
    "guitarra": "guitar",
    "piano": "piano",
    # corpo / aparência
    "cabelo": "hair",
    "cabelos": "hair",
    "cabeludo": "long-haired",
    "loiro": "blonde",
    "loira": "blonde",
    "ruivo": "redhead",
    "ruiva": "redhead",
    "moreno": "brunette",
    "morena": "brunette",
    "olho": "eye",
    "olhos": "eyes",
    "rosto": "face",
    "face": "face",
    "pele": "skin",
    "barba": "beard",
    "bigode": "mustache",
    "sorriso": "smile",
    "sorrindo": "smiling",
    "triste": "sad",
    "feliz": "happy",
    "serio": "serious",
    "bravo": "angry",
    "assustado": "scared",
    "calmo": "calm",
    "jovem": "young",
    "velho": "old",
    "velha": "old",
    "alto": "tall",
    "alta": "tall",
    "baixo": "short",
    "forte": "strong",
    "musculoso": "muscular",
    "magro": "skinny",
    "chifre": "horn",
    "chifres": "horns",
    "asa": "wing",
    "asas": "wings",
    "cauda": "tail",
    "presas": "fangs",
    "garras": "claws",
    "escamas": "scales",
    "pelo": "fur",
    "penas": "feathers",
    # cores
    "vermelho": "red",
    "vermelha": "red",
    "azul": "blue",
    "verde": "green",
    "amarelo": "yellow",
    "amarela": "yellow",
    "preto": "black",
    "preta": "black",
    "branco": "white",
    "branca": "white",
    "cinza": "gray",
    "rosa": "pink",
    "roxo": "purple",
    "roxa": "purple",
    "laranja": "orange",
    "marrom": "brown",
    "dourado": "golden",
    "dourada": "golden",
    "ouro": "gold",
    "prateado": "silver",
    "prata": "silver",
    "bronze": "bronze",
    "colorido": "colorful",
    "colorida": "colorful",
    "escuro": "dark",
    "escura": "dark",
    "claro": "bright",
    "clara": "bright",
    # ações / poses
    "usando": "wearing",
    "vestindo": "wearing",
    "segurando": "holding",
    "carregando": "carrying",
    "flutuando": "floating",
    "voando": "flying",
    "correndo": "running",
    "andando": "walking",
    "caminhando": "walking",
    "pulando": "jumping",
    "sentado": "sitting",
    "sentada": "sitting",
    "deitado": "lying down",
    "deitada": "lying down",
    "sobre": "on",
    "entre": "among",
    "perto": "near",
    "olhando": "looking at",
    "encarando": "staring at",
    "dancando": "dancing",
    "lutando": "fighting",
    "dormindo": "sleeping",
    "comendo": "eating",
    "lendo": "reading",
    "pintando": "painting",
    # estilos / luz / câmera
    "estilo": "style",
    "realista": "realistic",
    "fotorrealista": "photorealistic",
    "fotografia": "photograph",
    "foto": "photo",
    "retrato": "portrait",
    "pintura": "painting",
    "ilustracao": "illustration",
    "desenho": "drawing",
    "aquarela": "watercolor",
    "oleo": "oil painting",
    "anime": "anime",
    "manga": "manga",
    "cartoon": "cartoon",
    "quadrinhos": "comic book",
    "fantasia": "fantasy",
    "ficcao": "science fiction",
    "cientifica": "science fiction",
    "cyberpunk": "cyberpunk",
    "steampunk": "steampunk",
    "vitoriano": "victorian",
    "medieval": "medieval",
    "futurista": "futuristic",
    "antigo": "ancient",
    "moderno": "modern",
    "abstrato": "abstract",
    "minimalista": "minimalist",
    "cinematografico": "cinematic",
    "cinematografica": "cinematic",
    "dramatico": "dramatic",
    "dramatica": "dramatic",
    "epico": "epic",
    "epica": "epic",
    "sombrio": "dark",
    "sombria": "dark",
    "mistico": "mystical",
    "misterioso": "mysterious",
    "magico": "magical",
    "magica": "magical",
    "luz": "light",
    "iluminacao": "lighting",
    "sombra": "shadow",
    "sombras": "shadows",
    "brilho": "glow",
    "brilhante": "glowing",
    "neon": "neon",
    "volumetrico": "volumetric",
    "volumetrica": "volumetric",
    "detalhado": "detailed",
    "detalhada": "detailed",
    "detalhes": "details",
    "nitido": "sharp focus",
    "nitida": "sharp focus",
    "fundo": "background",
    "primeiro": "foreground",
    "plano": "plane",
    "close": "close-up",
    "panoramico": "panoramic",
    "panoramica": "panoramic",
    "aereo": "aerial",
    "aerea": "aerial",
    "grande": "large",
    "pequeno": "small",
    "pequena": "small",
    "vintage": "vintage",
    "retro": "retro",
    "textura": "texture",
    "detalhe": "detail",
}

_COLOR_WORDS = frozenset(
    {
        "red",
        "blue",
        "green",
        "yellow",
        "black",
        "white",
        "gray",
        "pink",
        "purple",
        "orange",
        "brown",
        "golden",
        "gold",
        "silver",
        "colorful",
    }
)

_CONCEPT_ALIASES: dict[str, tuple[str, ...]] = {
    "background": (
        "fundo",
        "background",
        "cenario",
        "setting",
        "ambiente",
        "paisagem",
        "backdrop",
    ),
    "clothes": (
        "roupa",
        "roupas",
        "vestimenta",
        "traje",
        "clothes",
        "clothing",
        "outfit",
        "figurino",
    ),
    "hair": ("cabelo", "cabelos", "hair", "penteado", "hairstyle"),
    "lighting": ("iluminacao", "luz", "lighting", "light", "luzes"),
    "style": ("estilo", "style", "arte", "art style"),
    "pose": ("pose", "postura", "posicao", "position"),
    "expression": ("expressao", "expression", "sorriso", "smile"),
    "colors": ("cor", "cores", "color", "colors", "paleta", "palette"),
}

_CONCEPT_TEMPLATES: dict[str, str] = {
    "background": "{value} background",
    "clothes": "wearing {value}",
    "hair": "{value} hair",
    "lighting": "{value} lighting",
    "style": "{value} style",
    "pose": "{value} pose",
    "expression": "{value} expression",
    "colors": "color palette {value}",
}

_HELP_TEXT = (
    "Sou o bot local do ShadowGenerator e lembro do contexto desta conversa. "
    "Envie uma descrição para criar uma cena e depois peça ajustes sem repetir tudo:\n"
    "• “adicione um chapéu vermelho” ou “com fundo de praia”\n"
    "• “mude o fundo para uma floresta” / “remova o chapéu”\n"
    "• “outra versão” ou “gere novamente” mantém a cena e varia a seed\n"
    "• “nova cena: ...” começa outra cena sem apagar esta conversa\n"
    "• “/contexto” mostra o que lembro e “/desfazer” restaura o prompt anterior.\n"
    f"Limite por mensagem: {MAX_CHAT_MESSAGE_LENGTH} caracteres. "
    "O bot funciona offline; os prompts em inglês rendem melhores imagens."
)

_INLINE_COLOR_RE = re.compile(
    r"\b("
    r"hat|cat|dog|dress|hair|eyes|eye|car|house|tree|flower|sky|shirt|jacket|"
    r"coat|cloak|cape|armor|sword|shield|bird|fish|dragon|wolf|fox|city|"
    r"castle|tower|boat|ship|moon|sun|star|rose|butterfly|horse|robot|"
    r"background|light|lighting|glow|flame|fire|fur|skin|mask|crown|boots|shoes"
    r")\s+(" + "|".join(sorted(_COLOR_WORDS)) + r")\b"
)


def fold_text(value: str) -> str:
    """Minúsculas e sem acentos preservando o comprimento (índices alinhados)."""
    output: list[str] = []
    for char in value:
        decomposed = unicodedata.normalize("NFD", char)
        base = decomposed[0] if decomposed else char
        output.append(base.lower() if len(base) == 1 else char.lower())
    return "".join(output)


def _collapse_spaces(value: str) -> str:
    return re.sub(r"\s+", " ", (value or "").strip())


def translate_pt_visual_fragment(text: str) -> str:
    """Traduz vocabulário visual comum pt-BR -> inglês mantendo o restante intacto."""
    if not text:
        return ""

    def replace_token(match: re.Match[str]) -> str:
        token = match.group(0)
        folded = fold_text(token)
        translated = _PT_VISUAL_WORDS.get(folded)
        if not translated:
            return token
        return translated

    translated = re.sub(r"[A-Za-zÀ-ÿ]+(?:-[A-Za-zÀ-ÿ]+)*", replace_token, text)
    # Corrige ordem "chapéu vermelho" -> "red hat" para os substantivos mais comuns.
    translated = _INLINE_COLOR_RE.sub(lambda m: f"{m.group(2)} {m.group(1)}", translated)
    return _collapse_spaces(translated)


def _trim_prompt(value: str) -> str:
    cleaned = _collapse_spaces(
        (value or "").replace("\n", " ").replace("\r", " ").replace("\t", " ")
    )
    return cleaned.strip(" ,;.")


def _join_prompt(base: str, addition: str) -> str:
    base_clean = _trim_prompt(base)
    addition_clean = _trim_prompt(addition)
    if not base_clean:
        result = addition_clean
    elif not addition_clean:
        result = base_clean
    else:
        result = f"{base_clean}, {addition_clean}"
    if len(result) <= MAX_EFFECTIVE_PROMPT:
        return result
    # Mantém o início da cena (assunto principal) e o detalhe mais recente.
    if not addition_clean:
        return base_clean[:MAX_EFFECTIVE_PROMPT].rstrip(" ,;.")
    budget = max(20, MAX_EFFECTIVE_PROMPT - len(addition_clean) - 2)
    suffix = addition_clean[-MAX_EFFECTIVE_PROMPT:]
    prefix = base_clean[:budget].rstrip(" ,;.")
    if not prefix:
        return suffix
    result = f"{prefix}, {suffix}"
    return result[:MAX_EFFECTIVE_PROMPT].rstrip(" ,;.")


def sanitize_state(raw: Any) -> dict[str, Any]:
    """Normaliza o JSON de estado da conversa vindo do banco."""
    source = raw if isinstance(raw, dict) else {}
    current = source.get("current_prompt")
    current_prompt = _trim_prompt(current) if isinstance(current, str) else ""
    previous_raw = source.get("previous_prompts")
    previous: list[str] = []
    if isinstance(previous_raw, list):
        for item in previous_raw:
            if isinstance(item, str):
                cleaned = _trim_prompt(item)
                if cleaned:
                    previous.append(cleaned)
    try:
        turn_count = max(0, int(source.get("turn_count", 0)))
    except (TypeError, ValueError):
        turn_count = 0
    last_intent = source.get("last_intent")
    last_user = source.get("last_user_message")
    return {
        "current_prompt": current_prompt,
        "previous_prompts": previous[-MAX_CHAT_STATE_PROMPTS:],
        "turn_count": turn_count,
        "last_intent": str(last_intent) if isinstance(last_intent, str) else "",
        "last_user_message": str(last_user) if isinstance(last_user, str) else "",
    }


def _push_prompt(state: dict[str, Any], new_prompt: str) -> None:
    old_prompt = str(state.get("current_prompt") or "")
    cleaned = _trim_prompt(new_prompt)
    if old_prompt and old_prompt != cleaned:
        history = [str(item) for item in state.get("previous_prompts") or []]
        history.append(old_prompt)
        state["previous_prompts"] = history[-MAX_CHAT_STATE_PROMPTS:]
    state["current_prompt"] = cleaned


def _slice_after(folded: str, original: str, pattern: str) -> str | None:
    match = re.match(pattern, folded, flags=re.IGNORECASE | re.DOTALL)
    if not match:
        return None
    return original[match.end() :].strip(" ,.;:-")


def _segments(prompt: str) -> list[str]:
    return [part.strip() for part in re.split(r"[,;]+", prompt) if part.strip()]


def _keywords_for_target(target: str) -> list[str]:
    folded = fold_text(target)
    tokens = re.findall(r"[a-z0-9]+", folded)
    keywords: list[str] = []
    for token in tokens:
        if len(token) < 3 or token in _STOPWORDS:
            continue
        keywords.append(token)
        translated = _PT_VISUAL_WORDS.get(token)
        if translated:
            for part in re.findall(r"[a-z0-9]+", fold_text(translated)):
                if len(part) >= 3 and part not in _STOPWORDS:
                    keywords.append(part)
    # Remove duplicatas preservando a ordem.
    return list(dict.fromkeys(keywords))


def _segment_has_any(segment: str, keywords: list[str]) -> bool:
    folded = fold_text(segment)
    for keyword in keywords:
        if not keyword:
            continue
        if " " in keyword:
            if keyword in folded:
                return True
            continue
        if re.search(rf"(?<![a-z0-9]){re.escape(keyword)}(?![a-z0-9])", folded):
            return True
    return False


def _replace_concept(prompt: str, concept: str, value: str) -> tuple[str, str]:
    folded_concept = fold_text(concept)
    concept_type = ""
    keywords: list[str] = []
    for kind, aliases in _CONCEPT_ALIASES.items():
        matched = [alias for alias in aliases if fold_text(alias) in folded_concept]
        if matched:
            concept_type = kind
            keywords.extend(fold_text(alias) for alias in aliases)
            break
    keywords.extend(_keywords_for_target(concept))
    keywords = list(dict.fromkeys(keywords))

    translated_value = translate_pt_visual_fragment(value)
    template = _CONCEPT_TEMPLATES.get(concept_type)
    replacement = template.format(value=translated_value) if template else translated_value

    segments = _segments(prompt)
    if keywords and segments:
        kept = [seg for seg in segments if not _segment_has_any(seg, keywords)]
        base = ", ".join(kept)
    else:
        base = prompt
    new_prompt = _join_prompt(base, replacement)
    return new_prompt, replacement


def _remove_from_prompt(prompt: str, target: str) -> tuple[str, bool]:
    keywords = _keywords_for_target(target)
    if not keywords:
        return prompt, False
    segments = _segments(prompt)
    kept = [seg for seg in segments if not _segment_has_any(seg, keywords)]
    if len(kept) == len(segments):
        return prompt, False
    return ", ".join(kept), True


def _make_title(message: str) -> str:
    cleaned = _collapse_spaces(message).strip(" -–—:;,.!?")
    if not cleaned:
        return DEFAULT_CONVERSATION_TITLE
    lowered = fold_text(cleaned)
    if lowered in {"ajuda", "/ajuda", "help", "/help"}:
        return "Ajuda do chat"
    if lowered in {"contexto", "/contexto", "lembrar", "/lembrar", "o que voce lembra"}:
        return "Contexto da conversa"
    # Títulos não devem expor comandos de barra.
    cleaned = re.sub(r"^/(?:[a-zA-Z-]+)\s*", "", cleaned).strip()
    if len(cleaned) > 60:
        return cleaned[:57].rstrip(" ,;.") + "…"
    return cleaned or DEFAULT_CONVERSATION_TITLE


def conversation_title_for_message(message: str, current_title: str) -> str:
    if current_title and current_title not in {"", DEFAULT_CONVERSATION_TITLE, "Nova conversa"}:
        return current_title
    return _make_title(message)


@dataclass(frozen=True)
class BotReply:
    reply: str
    effective_prompt: str
    intent: str
    state: dict[str, Any] = field(default_factory=dict)
    should_generate: bool = False
    force_random_seed: bool = False
    context_used: bool = False


def _base_state(raw_state: Any, message: str) -> dict[str, Any]:
    state = sanitize_state(raw_state)
    state["turn_count"] = int(state.get("turn_count", 0)) + 1
    state["last_user_message"] = _collapse_spaces(message)
    return state


def _finish(
    *,
    state: dict[str, Any],
    reply: str,
    effective_prompt: str,
    intent: str,
    should_generate: bool,
    force_random_seed: bool = False,
    context_used: bool = False,
) -> BotReply:
    state["last_intent"] = intent
    return BotReply(
        reply=reply,
        effective_prompt=_trim_prompt(effective_prompt),
        intent=intent,
        state=state,
        should_generate=should_generate,
        force_random_seed=force_random_seed,
        context_used=context_used,
    )


def process_chat_message(
    message: str,
    raw_state: Any,
    *,
    has_generation: bool = True,
) -> BotReply:
    """Processa uma mensagem do usuário e devolve resposta + novo estado + prompt."""
    raw = _collapse_spaces(message)
    if not raw:
        raise ValueError("A mensagem não pode estar vazia.")
    if len(raw) > MAX_CHAT_MESSAGE_LENGTH:
        raise ValueError(
            f"A mensagem deve ter no máximo {MAX_CHAT_MESSAGE_LENGTH} caracteres."
        )

    state = _base_state(raw_state, raw)
    folded = fold_text(raw)
    current_prompt = str(state.get("current_prompt") or "")
    previous_prompts = list(state.get("previous_prompts") or [])

    # ---------------------------------------------------------------- comandos
    if folded.startswith(("/ajuda", "/help")) or folded in {"ajuda", "help", "comandos"}:
        return _finish(
            state=state,
            reply=_HELP_TEXT,
            effective_prompt=current_prompt,
            intent="help",
            should_generate=False,
            context_used=bool(current_prompt),
        )

    context_cues = {
        "contexto",
        "/contexto",
        "lembrar",
        "/lembrar",
        "memory",
        "/memory",
        "o que voce lembra",
        "o que voce lembra?",
        "qual e o contexto",
        "qual o contexto",
        "mostrar contexto",
        "/contexto atual",
    }
    if (
        folded in context_cues
        or folded.startswith("o que voce lembra")
        or folded.startswith("qual e o contexto")
        or folded.startswith("qual o contexto")
        or folded.startswith("me mostre o contexto")
    ):
        if current_prompt:
            lines = [
                "Aqui está o que eu lembro desta conversa:",
                f"• Cena atual: {current_prompt}",
            ]
            if previous_prompts:
                lines.append(
                    "• Versões anteriores guardadas para /desfazer: "
                    f"{len(previous_prompts)}"
                )
            lines.append(f"• Interações nesta conversa: {state['turn_count']}")
            reply = "\n".join(lines)
        else:
            reply = (
                "Ainda não tenho uma cena definida nesta conversa. "
                "Descreva a primeira imagem para eu começar a lembrar do contexto."
            )
        return _finish(
            state=state,
            reply=reply,
            effective_prompt=current_prompt,
            intent="context",
            should_generate=False,
            context_used=bool(current_prompt),
        )

    undo_cues = {
        "desfazer",
        "/desfazer",
        "undo",
        "/undo",
        "voltar",
        "volte",
        "voltar ao anterior",
        "desfazer ultima alteracao",
        "desfazer a ultima alteracao",
    }
    if folded in undo_cues or folded.startswith("/desfazer"):
        if previous_prompts:
            restored = str(previous_prompts.pop()).strip()
            state["previous_prompts"] = previous_prompts
            state["current_prompt"] = restored
            should_generate = bool(has_generation and restored)
            reply = (
                "Desfiz a última alteração da cena e restaurei o prompt anterior."
                if should_generate
                else "Restaurei o prompt anterior da cena."
            )
            return _finish(
                state=state,
                reply=reply,
                effective_prompt=restored,
                intent="undo",
                should_generate=should_generate,
                context_used=True,
            )
        return _finish(
            state=state,
            reply="Ainda não há uma alteração anterior para desfazer nesta conversa.",
            effective_prompt=current_prompt,
            intent="undo_empty",
            should_generate=False,
            context_used=bool(current_prompt),
        )

    # "nova cena" / "new scene" / "recomeçar" sem apagar a conversa.
    new_scene_patterns = (
        r"^(?:nova\s+cena|novo\s+assunto|novo\s+prompt|new\s+scene|reset(?:\s+scene)?)"
        r"(?:\s*[:\-–—]\s*|\s+|$)",
    )
    for pattern in new_scene_patterns:
        remainder = _slice_after(folded, raw, pattern)
        if remainder is not None:
            if not remainder.strip():
                state["current_prompt"] = ""
                return _finish(
                    state=state,
                    reply=(
                        "Certo! Comecei uma nova cena nesta mesma conversa. "
                        "Descreva a imagem que você quer agora."
                    ),
                    effective_prompt="",
                    intent="new_scene_pending",
                    should_generate=False,
                    context_used=bool(current_prompt),
                )
            effective = translate_pt_visual_fragment(remainder)
            _push_prompt(state, effective)
            return _finish(
                state=state,
                reply=(
                    "Criei uma nova cena a partir da sua descrição e mantive o histórico "
                    "desta conversa."
                    if has_generation
                    else "Defini uma nova cena a partir da sua descrição."
                ),
                effective_prompt=effective,
                intent="new_scene",
                should_generate=has_generation,
                context_used=False,
            )

    # Variação / regeneração: mantém o prompt atual e usa nova seed.
    variation_cues = {
        "outra versao",
        "outra versao?",
        "variacao",
        "varie",
        "variar",
        "gere novamente",
        "gerar novamente",
        "gere de novo",
        "gerar de novo",
        "tente novamente",
        "outra vez",
        "de novo",
        "mais uma",
        "mais uma versao",
        "regenerate",
        "another version",
        "variation",
        "again",
        "try again",
        "another one",
    }
    variation_prefixes = (
        "outra versao",
        "faca outra versao",
        "gere outra versao",
        "gere novamente",
        "gerar novamente",
        "tente novamente",
        "another version",
        "regenerate",
    )
    if current_prompt and (
        folded in variation_cues or folded.startswith(variation_prefixes)
    ):
        modifier = ""
        for prefix in variation_prefixes:
            if folded.startswith(prefix):
                rest = raw[len(prefix) :].strip(" ,.;:-")
                if rest and fold_text(rest) not in variation_cues:
                    modifier = translate_pt_visual_fragment(rest)
                break
        effective = _join_prompt(current_prompt, modifier) if modifier else current_prompt
        if modifier:
            _push_prompt(state, effective)
        return _finish(
            state=state,
            reply=(
                "Reaproveitei o prompt atual com uma nova seed e enviei a variação para a fila."
                if has_generation
                else "Prompt atual mantido para uma nova variação."
            ),
            effective_prompt=effective,
            intent="variation",
            should_generate=has_generation,
            force_random_seed=True,
            context_used=True,
        )

    # "mude para ..." / "troque para ..." costuma pedir uma nova cena completa.
    change_to_pattern = (
        r"^(?:mude|muda|troque|troca|mude\s+tudo\s+para|transforme\s+em)\s+para\s+"
    )
    change_to = _slice_after(folded, raw, change_to_pattern)
    if change_to:
        effective = translate_pt_visual_fragment(change_to)
        _push_prompt(state, effective)
        return _finish(
            state=state,
            reply=(
                "Substituí a cena pela nova descrição."
                if current_prompt
                else "Criei a cena a partir da sua descrição."
            ),
            effective_prompt=effective,
            intent="new_scene",
            should_generate=has_generation,
            context_used=False,
        )

    # Troca de um elemento mantendo o restante da cena.
    replace_pattern = (
        r"^(?:mude|muda|troque|troca|substitua|substitui|altere|altera|change|replace|swap)"
        r"\s+(?:o\s+|a\s+|os\s+|as\s+|the\s+)?(.+?)\s+(?:para|por|to|with|by)\s+(.+)$"
    )
    replace_match = re.match(replace_pattern, folded, flags=re.IGNORECASE | re.DOTALL)
    if replace_match and current_prompt:
        concept_start, concept_end = replace_match.span(1)
        value_start, value_end = replace_match.span(2)
        concept = raw[concept_start:concept_end].strip()
        value = raw[value_start:value_end].strip()
        new_prompt, replacement = _replace_concept(current_prompt, concept, value)
        _push_prompt(state, new_prompt)
        return _finish(
            state=state,
            reply=(
                f"Atualizei “{concept}” para “{value}” mantendo o restante da cena "
                f"({replacement})."
                if has_generation
                else f"Atualizei “{concept}” para “{value}” no contexto da cena."
            ),
            effective_prompt=new_prompt,
            intent="replace",
            should_generate=has_generation,
            context_used=True,
        )

    # Remoção de um detalhe da cena.
    remove_pattern = (
        r"^(?:remova|remove|remover|tire|tira|retire|retira|exclua|exclui|"
        r"take\s+out|remove|without|sem)\s+(?:o\s+|a\s+|os\s+|as\s+|the\s+)?"
    )
    remove_target = _slice_after(folded, raw, remove_pattern)
    if remove_target and current_prompt:
        new_prompt, removed = _remove_from_prompt(current_prompt, remove_target)
        if not new_prompt.strip():
            old_prompt = current_prompt
            state["current_prompt"] = ""
            if old_prompt:
                history = [str(item) for item in state.get("previous_prompts") or []]
                history.append(old_prompt)
                state["previous_prompts"] = history[-MAX_CHAT_STATE_PROMPTS:]
            return _finish(
                state=state,
                reply=(
                    "Removi esse elemento e a cena ficou vazia. "
                    "Descreva o que deve aparecer agora ou use /desfazer."
                ),
                effective_prompt="",
                intent="remove_empty",
                should_generate=False,
                context_used=True,
            )
        if removed:
            _push_prompt(state, new_prompt)
            reply = (
                f"Removi “{remove_target}” da cena e enviei a atualização para a fila."
                if has_generation
                else f"Removi “{remove_target}” do contexto da cena."
            )
            return _finish(
                state=state,
                reply=reply,
                effective_prompt=new_prompt,
                intent="remove",
                should_generate=has_generation,
                context_used=True,
            )
        # Não encontrou o trecho: registra no prompt como "without ..." para o modelo.
        translated_target = translate_pt_visual_fragment(remove_target)
        new_prompt = _join_prompt(current_prompt, f"without {translated_target}")
        _push_prompt(state, new_prompt)
        return _finish(
            state=state,
            reply=(
                f"Não encontrei “{remove_target}” separado no prompt atual; "
                "reforcei a ausência desse elemento na cena."
            ),
            effective_prompt=new_prompt,
            intent="remove_fallback",
            should_generate=has_generation,
            context_used=True,
        )

    # Adição explícita de detalhe à cena atual.
    add_patterns = (
        r"^(?:adicione|adiciona|acrescente|acrescenta|inclua|inclui|coloque|coloca|"
        r"ponha|poe|bote|add|include|put)(?:\s+(?:tambem|also))?\s+",
        r"^(?:tambem\s+quero|tambem\s+tenha|quero\s+que\s+tenha|also\s+want|with)\s+",
        r"^(?:com|incluindo|including)\s+",
    )
    if current_prompt:
        for pattern in add_patterns:
            addition_raw = _slice_after(folded, raw, pattern)
            if addition_raw is None:
                continue
            addition = translate_pt_visual_fragment(addition_raw)
            if not addition:
                continue
            new_prompt = _join_prompt(current_prompt, addition)
            _push_prompt(state, new_prompt)
            return _finish(
                state=state,
                reply=(
                    "Mantive a cena anterior e adicionei o novo detalhe ao prompt. "
                    "Enviei a atualização para a fila."
                    if has_generation
                    else "Mantive a cena anterior e adicionei o novo detalhe ao contexto."
                ),
                effective_prompt=new_prompt,
                intent="add",
                should_generate=has_generation,
                context_used=True,
            )

    # Mensagem curta com conectivo inicial ("e ...", "agora ...", "depois ...").
    connector_pattern = (
        r"^(?:e|tambem|agora|depois|em\s+seguida|alem\s+disso|and|also|then|now|plus)\s+"
    )
    connector_raw = _slice_after(folded, raw, connector_pattern)
    if connector_raw and current_prompt:
        addition = translate_pt_visual_fragment(connector_raw)
        if addition:
            new_prompt = _join_prompt(current_prompt, addition)
            _push_prompt(state, new_prompt)
            return _finish(
                state=state,
                reply=(
                    "Continuei a partir da cena atual e acrescentei o detalhe. "
                    "Enviei para a fila."
                    if has_generation
                    else "Continuei a partir da cena atual e acrescentei o detalhe."
                ),
                effective_prompt=new_prompt,
                intent="continue",
                should_generate=has_generation,
                context_used=True,
            )

    # Referência explícita à cena anterior sem comando específico: acrescenta.
    reference_hints = (
        "mesma cena",
        "mesmo cenario",
        "mesmo fundo",
        "mesmo estilo",
        "mesmo personagem",
        "mesma personagem",
        "nessa cena",
        "nesta cena",
        "nesse cenario",
        "neste cenario",
        "mantenha",
        "mantendo",
        "conserve",
        "preserve",
        "same scene",
        "same character",
        "same style",
        "keep ",
    )
    if current_prompt and any(hint in folded for hint in reference_hints):
        addition = translate_pt_visual_fragment(raw)
        new_prompt = _join_prompt(current_prompt, addition)
        _push_prompt(state, new_prompt)
        return _finish(
            state=state,
            reply=(
                "Mantive o contexto da cena anterior e acrescentei sua orientação. "
                "Enviei a atualização para a fila."
                if has_generation
                else "Mantive o contexto da cena anterior e acrescentei sua orientação."
            ),
            effective_prompt=new_prompt,
            intent="continue",
            should_generate=has_generation,
            context_used=True,
        )

    # Nova cena independente (mesmo dentro da mesma conversa).
    effective = translate_pt_visual_fragment(raw)
    _push_prompt(state, effective)
    return _finish(
        state=state,
        reply=(
            "Criei uma nova cena a partir da sua descrição e enviei para a fila."
            if has_generation
            else "Registrei a nova cena no contexto da conversa."
        ),
        effective_prompt=effective,
        intent="new_scene",
        should_generate=has_generation,
        context_used=False,
    )


def title_for_first_message(message: str, current_title: str) -> str:
    """Expõe a regra de título para a rota de chat."""
    return conversation_title_for_message(message, current_title)
