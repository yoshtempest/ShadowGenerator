"""Armazenamento local dos arquivos de imagem e thumbnails."""

from __future__ import annotations

import io
import json
import logging
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import uuid4

from PIL import Image as PILImage
from PIL import ImageFilter, ImageOps, PngImagePlugin, UnidentifiedImageError

from app.config import Settings
from app.db_models import Image

logger = logging.getLogger(__name__)

THUMBNAIL_BACKGROUND = (20, 20, 28, 255)


@dataclass(frozen=True)
class StoredImage:
    filename: str
    thumbnail_filename: str | None
    width: int
    height: int
    file_size: int


class ImageStorage:
    def __init__(self, settings: Settings) -> None:
        self.images_dir = settings.images_dir
        self.thumbnails_dir = settings.thumbnails_dir
        self.thumbnail_size = settings.thumbnail_size
        self.thumbnail_quality = settings.thumbnail_quality

    def save(
        self,
        image_id: str,
        data: bytes,
        metadata: dict[str, Any] | None = None,
        *,
        sharpen: bool = False,
    ) -> StoredImage:
        if not data:
            raise ValueError("O motor retornou uma imagem vazia.")
        try:
            with PILImage.open(io.BytesIO(data)) as probe:
                probe.verify()
            with PILImage.open(io.BytesIO(data)) as opened:
                opened.load()
                width, height = opened.size
                fmt = (opened.format or "PNG").upper()
                working: PILImage.Image = opened
                if sharpen:
                    working = self._apply_subtle_sharpen(opened)
                if fmt == "PNG":
                    extension = ".png"
                    if metadata or sharpen:
                        payload = self._png_with_metadata(working, metadata or {})
                    else:
                        payload = data
                    rgb = self._flatten_for_thumbnail(working)
                elif fmt == "JPEG":
                    extension = ".jpg"
                    if sharpen:
                        buffer = io.BytesIO()
                        working.convert("RGB").save(buffer, format="JPEG", quality=94)
                        payload = buffer.getvalue()
                    else:
                        payload = data
                    rgb = self._flatten_for_thumbnail(working)
                elif fmt == "WEBP":
                    extension = ".webp"
                    if sharpen:
                        buffer = io.BytesIO()
                        working.save(buffer, format="WEBP", quality=94)
                        payload = buffer.getvalue()
                    else:
                        payload = data
                    rgb = self._flatten_for_thumbnail(working)
                else:
                    extension = ".png"
                    buffer = io.BytesIO()
                    working.save(buffer, format="PNG")
                    payload = buffer.getvalue()
                    rgb = self._flatten_for_thumbnail(working)
        except (UnidentifiedImageError, OSError, ValueError) as exc:
            raise ValueError(f"O motor retornou dados de imagem inválidos: {exc}") from exc

        self.images_dir.mkdir(parents=True, exist_ok=True)
        self.thumbnails_dir.mkdir(parents=True, exist_ok=True)

        filename = f"{image_id}{extension}"
        self._atomic_write(self.images_dir / filename, payload)

        thumbnail_filename: str | None = f"{image_id}.webp"
        try:
            thumbnail = rgb.copy()
            thumbnail.thumbnail(
                (self.thumbnail_size, self.thumbnail_size), PILImage.Resampling.LANCZOS
            )
            buffer = io.BytesIO()
            thumbnail.save(
                buffer,
                format="WEBP",
                quality=self.thumbnail_quality,
                method=4,
            )
            self._atomic_write(self.thumbnails_dir / thumbnail_filename, buffer.getvalue())
        except Exception:
            logger.exception("Falha ao gerar miniatura para a imagem %s", image_id)
            thumbnail_filename = None

        return StoredImage(
            filename=filename,
            thumbnail_filename=thumbnail_filename,
            width=width,
            height=height,
            file_size=len(payload),
        )

    def delete(self, image: Image) -> None:
        self.delete_files(image.filename, image.thumbnail_filename)

    def delete_files(self, filename: str, thumbnail_filename: str | None) -> None:
        targets = [self.images_dir / Path(filename).name]
        if thumbnail_filename:
            targets.append(self.thumbnails_dir / Path(thumbnail_filename).name)
        for target in targets:
            try:
                target.unlink(missing_ok=True)
            except OSError:
                logger.warning("Não foi possível remover o arquivo %s", target)

    def image_path(self, image: Image) -> Path:
        return self.images_dir / Path(image.filename).name

    def read_bytes(self, image: Image) -> bytes:
        path = self.image_path(image)
        return path.read_bytes()

    @staticmethod
    def _apply_subtle_sharpen(image: PILImage.Image) -> PILImage.Image:
        """Unsharp mask muito sutil para compensar maciez da reamostragem sem criar halos."""
        if image.mode in ("RGBA", "LA"):
            rgba = image.convert("RGBA")
            rgb, alpha = rgba.convert("RGB"), rgba.getchannel("A")
            sharpened = rgb.filter(ImageFilter.UnsharpMask(radius=1.0, percent=30, threshold=3))
            sharpened.putalpha(alpha)
            return sharpened
        return image.convert("RGB").filter(
            ImageFilter.UnsharpMask(radius=1.0, percent=30, threshold=3)
        )

    def thumbnail_path(self, image: Image) -> Path | None:
        if not image.thumbnail_filename:
            return None
        return self.thumbnails_dir / Path(image.thumbnail_filename).name

    @staticmethod
    def _png_with_metadata(image: PILImage.Image, metadata: dict[str, Any]) -> bytes:
        """Reencoda o PNG sem perdas adicionando os parâmetros de geração."""
        info = PngImagePlugin.PngInfo()
        payload = json.dumps(metadata, ensure_ascii=False, sort_keys=True)
        info.add_text("shadowgenerator", payload, zip=True)
        summary_lines = [
            str(metadata.get("prompt", "")),
            f"Negative prompt: {metadata.get('negative_prompt', '')}",
            (
                f"Steps: {metadata.get('steps')}, Sampler: {metadata.get('sampler')}, "
                f"Scheduler: {metadata.get('scheduler')}, CFG scale: {metadata.get('cfg')}, "
                f"Seed: {metadata.get('seed')}, Size: {metadata.get('width')}x"
                f"{metadata.get('height')}, Model: {metadata.get('model')}, "
                f"VAE: {metadata.get('vae')}, Clip skip: {metadata.get('clip_skip')}"
            ),
        ]
        info.add_text("parameters", "\n".join(summary_lines), zip=True)
        buffer = io.BytesIO()
        image.save(buffer, format="PNG", pnginfo=info)
        return buffer.getvalue()

    @staticmethod
    def _flatten_for_thumbnail(image: PILImage.Image) -> PILImage.Image:
        image = ImageOps.exif_transpose(image)
        has_alpha = image.mode in ("RGBA", "LA") or (
            image.mode == "P" and "transparency" in image.info
        )
        if has_alpha:
            rgba = image.convert("RGBA")
            background = PILImage.new("RGBA", rgba.size, THUMBNAIL_BACKGROUND)
            return PILImage.alpha_composite(background, rgba).convert("RGB")
        return image.convert("RGB")

    @staticmethod
    def _atomic_write(path: Path, data: bytes) -> None:
        temp_path = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
        try:
            temp_path.write_bytes(data)
            os.replace(temp_path, path)
        finally:
            temp_path.unlink(missing_ok=True)
