"""Leitura leve de memória RAM/swap do host Linux (sem dependências externas)."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Literal

MemoryProfileName = Literal["low", "balanced"]

LOW_RAM_THRESHOLD_MB = 12 * 1024
LOW_VRAM_THRESHOLD_MB = 6500


@dataclass(frozen=True)
class HostMemoryInfo:
    ram_total_mb: int | None = None
    ram_available_mb: int | None = None
    swap_total_mb: int | None = None
    swap_used_mb: int | None = None


def read_host_memory(meminfo_path: Path = Path("/proc/meminfo")) -> HostMemoryInfo:
    """Lê /proc/meminfo no Linux; retorna campos None se indisponível."""
    try:
        text = meminfo_path.read_text(encoding="utf-8")
    except OSError:
        return HostMemoryInfo()

    values_kb: dict[str, int] = {}
    for line in text.splitlines():
        if ":" not in line:
            continue
        key, rest = line.split(":", 1)
        parts = rest.strip().split()
        if not parts:
            continue
        try:
            values_kb[key.strip()] = int(parts[0])
        except ValueError:
            continue

    def kb_to_mb(key: str) -> int | None:
        raw = values_kb.get(key)
        return raw // 1024 if raw is not None else None

    ram_total = kb_to_mb("MemTotal")
    ram_available = kb_to_mb("MemAvailable")
    if ram_available is None:
        ram_available = kb_to_mb("MemFree")
    swap_total = kb_to_mb("SwapTotal")
    swap_free = kb_to_mb("SwapFree")
    swap_used = (
        max(0, swap_total - swap_free)
        if swap_total is not None and swap_free is not None
        else None
    )
    return HostMemoryInfo(
        ram_total_mb=ram_total,
        ram_available_mb=ram_available,
        swap_total_mb=swap_total,
        swap_used_mb=swap_used,
    )


def resolve_memory_profile(
    configured: str = "auto",
    *,
    low_memory_override: bool | None = None,
    ram_total_mb: int | None = None,
    vram_total_mb: int | None = None,
) -> MemoryProfileName:
    """Resolve o perfil de memória ativo ('low' para 6 GB VRAM / 8 GB RAM ou 'balanced')."""
    if low_memory_override is True:
        return "low"
    normalized = (configured or "auto").strip().lower()
    if normalized == "low":
        return "low"
    if normalized in ("balanced", "high", "normal"):
        return "balanced"
    if low_memory_override is False:
        return "balanced"
    if ram_total_mb is not None and ram_total_mb < LOW_RAM_THRESHOLD_MB:
        return "low"
    if vram_total_mb is not None and vram_total_mb <= LOW_VRAM_THRESHOLD_MB:
        return "low"
    return "balanced"
