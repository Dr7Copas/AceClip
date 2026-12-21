"""Mudanças na lista de sobreposições (a lista nova vai inteira para o projeto)."""

from app.domain.errors import DomainValidationError
from app.domain.overlays.model import Overlay

DEFAULT_SECONDS = 5  # quando o cursor está no fim (ou não há vídeo): 5 s a partir dele


def default_window(cursor: int, duration: int, frames_per_second: int) -> tuple[int, int]:
    """Do cursor até o fim do vídeo (um logo costuma ficar o vídeo todo)."""
    cursor = max(0, cursor)
    if duration > cursor:
        return cursor, duration
    return cursor, cursor + DEFAULT_SECONDS * max(1, frames_per_second)


def with_added(overlays: tuple[Overlay, ...], overlay: Overlay) -> tuple[Overlay, ...]:
    """A nova fica por cima das outras."""
    return (*overlays, overlay)


def with_replaced(overlays: tuple[Overlay, ...], overlay: Overlay) -> tuple[Overlay, ...]:
    if all(o.overlay_id != overlay.overlay_id for o in overlays):
        raise DomainValidationError("Sobreposição não encontrada")
    return tuple(overlay if o.overlay_id == overlay.overlay_id else o for o in overlays)


def without(overlays: tuple[Overlay, ...], overlay_id: str) -> tuple[Overlay, ...]:
    kept = tuple(o for o in overlays if o.overlay_id != overlay_id)
    if len(kept) == len(overlays):
        raise DomainValidationError("Sobreposição não encontrada")
    return kept
