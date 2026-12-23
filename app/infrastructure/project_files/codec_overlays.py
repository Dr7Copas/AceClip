"""Estilo das legendas e sobreposições no documento ``.aceclip`` (v10)."""

from fractions import Fraction
from pathlib import Path
from typing import Any

from app.domain.captions import (
    CaptionAnimation,
    CaptionBackground,
    CaptionPosition,
    CaptionSize,
    CaptionStyle,
)
from app.domain.overlays import Overlay, OverlayBlend, OverlayKind, OverlayPosition
from app.infrastructure.project_files.file_refs import file_ref, resolve_file
from app.infrastructure.project_files.schema_v10 import CaptionStyleV10, OverlayV10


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
        "animation": style.animation.value,
        "animation_speed": style.animation_speed,
        "animation_intensity": style.animation_intensity,
        "scale": style.scale,
        "offset_y": style.offset_y,
        "spacing": style.spacing,
        "glow": style.glow,
        "shadow": style.shadow,
        "emphasis": style.emphasis,
    }


def to_caption_style(document: CaptionStyleV10, base_dir: Path | None) -> CaptionStyle:
    return CaptionStyle(
        document.font, CaptionSize(document.size), CaptionPosition(document.position),
        document.text_color, document.highlight, CaptionBackground(document.background),
        document.uppercase, resolve_file(document.font_file, base_dir),
        CaptionAnimation(document.animation), document.animation_speed,
        document.animation_intensity, document.scale, document.offset_y, document.spacing,
        document.glow, document.shadow, document.emphasis,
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
        "media_id": overlay.media_id,
        "source_in": {
            "numerator": overlay.source_in.numerator,
            "denominator": overlay.source_in.denominator,
        },
        "loop": overlay.loop,
        "blend": overlay.blend.value,
        "fill": overlay.fill,
    }


def to_overlay(document: OverlayV10, base_dir: Path | None) -> Overlay:
    return Overlay(
        document.overlay_id, OverlayKind(document.kind), document.start, document.end,
        OverlayPosition(document.position), document.size, document.opacity,
        resolve_file(document.image, base_dir), document.text, document.font,
        resolve_file(document.font_file, base_dir), document.color,
        document.media_id, Fraction(document.source_in.numerator, document.source_in.denominator),
        document.loop, OverlayBlend(document.blend), document.fill,
    )  # fmt: skip
