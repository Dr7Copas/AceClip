"""Sobreposições do projeto (imagem, logo, texto) presas a quadros da timeline."""

from app.domain.overlays.edits import default_window, with_added, with_replaced, without
from app.domain.overlays.model import (
    IMAGE_EXTENSIONS,
    MAX_OVERLAY_TEXT,
    Overlay,
    OverlayBlend,
    OverlayKind,
    OverlayPosition,
    checked_overlays,
    new_overlay_id,
)

__all__ = [
    "IMAGE_EXTENSIONS",
    "MAX_OVERLAY_TEXT",
    "Overlay",
    "OverlayBlend",
    "OverlayKind",
    "OverlayPosition",
    "checked_overlays",
    "default_window",
    "new_overlay_id",
    "with_added",
    "with_replaced",
    "without",
]
