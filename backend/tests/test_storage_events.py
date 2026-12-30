from __future__ import annotations

import asyncio
import io
from pathlib import Path

import pytest
from PIL import Image as PILImage
from PIL.PngImagePlugin import PngInfo

from app.config import Settings
from app.services.events import EventBus
from app.services.storage import ImageStorage


def make_settings(tmp_path: Path) -> Settings:
    return Settings(
        _env_file=None,
        data_dir=tmp_path / "data",
        comfyui_dir=tmp_path / "comfy",
        static_dir=tmp_path / "dist",
    )


def test_storage_saves_original_bytes_and_thumbnail(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    settings.ensure_directories()
    storage = ImageStorage(settings)

    info = PngInfo()
    info.add_text("prompt", "guerreiro dourado")
    buffer = io.BytesIO()
    PILImage.new("RGB", (1200, 800), (10, 20, 30)).save(buffer, format="PNG", pnginfo=info)
    original = buffer.getvalue()

    stored = storage.save("img-1", original)
    assert stored.filename == "img-1.png"
    assert stored.thumbnail_filename == "img-1.webp"
    assert (stored.width, stored.height) == (1200, 800)
    assert stored.file_size == len(original)

    saved_bytes = (settings.images_dir / "img-1.png").read_bytes()
    assert saved_bytes == original  # metadados originais do ComfyUI preservados

    with PILImage.open(settings.thumbnails_dir / "img-1.webp") as thumbnail:
        assert thumbnail.format == "WEBP"
        assert thumbnail.mode == "RGB"
        assert max(thumbnail.size) <= 512
        assert thumbnail.size == (512, 341)

    storage.delete_files(stored.filename, stored.thumbnail_filename)
    assert not (settings.images_dir / "img-1.png").exists()
    assert not (settings.thumbnails_dir / "img-1.webp").exists()
    # Excluir novamente não deve lançar erro.
    storage.delete_files(stored.filename, stored.thumbnail_filename)


def test_storage_flattens_alpha_in_thumbnail(tmp_path: Path) -> None:
    settings = make_settings(tmp_path)
    settings.ensure_directories()
    storage = ImageStorage(settings)
    buffer = io.BytesIO()
    PILImage.new("RGBA", (64, 64), (255, 0, 0, 0)).save(buffer, format="PNG")
    stored = storage.save("alpha", buffer.getvalue())
    assert stored.thumbnail_filename == "alpha.webp"
    with PILImage.open(settings.thumbnails_dir / "alpha.webp") as thumbnail:
        assert thumbnail.mode == "RGB"
        assert thumbnail.size == (64, 64)
        # Fundo escuro composto, não preto puro nem vermelho.
        pixel = thumbnail.getpixel((0, 0))
        assert all(
            abs(channel - expected) <= 3
            for channel, expected in zip(pixel, (20, 20, 28), strict=True)
        )


def test_storage_rejects_invalid_data(tmp_path: Path) -> None:
    storage = ImageStorage(make_settings(tmp_path))
    with pytest.raises(ValueError):
        storage.save("bad", b"")
    with pytest.raises(ValueError):
        storage.save("bad", b"not an image")


async def test_event_bus_fanout_unsubscribe_and_slow_consumer() -> None:
    bus = EventBus(max_queue_size=2)
    first = bus.subscribe()
    second = bus.subscribe()
    assert bus.subscriber_count == 2

    bus.publish("a", {"n": 1})
    bus.publish("b", {"n": 2})
    bus.publish("c", {"n": 3})

    # Assinantes lentos perdem o evento mais antigo e mantêm os dois mais recentes.
    assert (await first.get())["data"] == {"n": 2}
    assert (await first.get())["data"] == {"n": 3}
    assert first.empty()
    assert (await second.get())["data"] == {"n": 2}
    assert (await second.get())["data"] == {"n": 3}

    bus.unsubscribe(second)
    bus.unsubscribe(first)
    assert bus.subscriber_count == 0
    bus.publish("d", {})  # sem assinantes não deve falhar
    assert second.empty()


async def test_event_bus_is_per_subscriber() -> None:
    bus = EventBus()
    queue = bus.subscribe()
    bus.publish("ping", {"x": 1})
    event = await asyncio.wait_for(queue.get(), timeout=1)
    assert event["type"] == "ping"
