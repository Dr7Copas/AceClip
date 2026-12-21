"""Estilo das legendas e sobreposições no documento ``.aceclip`` (v9)."""

import os
from pathlib import Path
from typing import Any

from app.domain.captions import CaptionBackground, CaptionPosition, CaptionSize, CaptionStyle
from app.domain.overlays import Overlay, OverlayKind, OverlayPosition
from app.infrastructure.project_files.codec_media import _relative_path
from app.infrastructure.project_files.schema_v9 import CaptionStyleV9, FileRefV9, OverlayV9


def file_ref(path: Path | None, base_dir: Path | None) -> dict[str, Any] | None:
    if path is None:
        return None
    return {"path": str(path), "relative_path": _relative_path(path, base_dir)}


def resolve_file(document: FileRefV9 | None, base_dir: Path | None) -> Path | None:
    """O caminho gravado; se o arquivo sumiu (pasta movida junto), o relativo ao projeto."""
    if document is None:
        return None
    absolute = Path(document.path)
    if base_dir is None or document.relative_path is None or os.path.isfile(absolute):
        return absolute
    candidate = Path(os.path.normpath(base_dir / document.relative_path))
    return candidate if candidate.is_file() else absolute


def caption_style_to_document(style: CaptionStyle, base_dir: Path | None = None) -> dict[str, Any]:
    return {
        "font": style.font,
        "font_file": file_ref(style.font_path, base_dir),
        "size": style.size.value,
        "position": style.position.value,
        "text_color": style.text_color,
        "highlight": style.highlight,
        "background": style.background.value,
        "uppercase": style.uppercase,
    }


def to_caption_style(document: CaptionStyleV9, base_dir: Path | None) -> CaptionStyle:
    return CaptionStyle(
        document.font, CaptionSize(document.size), CaptionPosition(document.position),
        document.text_color, document.highlight, CaptionBackground(document.background),
        document.uppercase, resolve_file(document.font_file, base_dir),
    )  # fmt: skip


def overlay_to_document(overlay: Overlay, base_dir: Path | None = None) -> dict[str, Any]:
    return {
        "overlay_id": overlay.overlay_id,
        "kind": overlay.kind.value,
        "start": overlay.start,
        "end": overlay.end,
        "position": overlay.position.value,
        "size": overlay.size,
        "opacity": overlay.opacity,
        "image": file_ref(overlay.image, base_dir),
        "text": overlay.text,
        "font": overlay.font,
        "font_file": file_ref(overlay.font_path, base_dir),
        "color": overlay.color,
    }


def to_overlay(document: OverlayV9, base_dir: Path | None) -> Overlay:
    return Overlay(
        document.overlay_id, OverlayKind(document.kind), document.start, document.end,
        OverlayPosition(document.position), document.size, document.opacity,
        resolve_file(document.image, base_dir), document.text, document.font,
        resolve_file(document.font_file, base_dir), document.color,
    )  # fmt: skip
