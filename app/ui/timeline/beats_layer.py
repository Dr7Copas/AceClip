"""Batidas das músicas desenhadas na timeline e oferecidas ao encaixe (sem regras: os quadros
vêm prontos da aplicação, por clipe)."""

from bisect import bisect_left, bisect_right
from itertools import pairwise

from PySide6.QtCore import QRect
from PySide6.QtGui import QColor, QPainter, QPen

from app.ui.style import ACCENT
from app.ui.timeline.geometry import RULER_HEIGHT, TimelineGeometry
from app.ui.timeline.snapping import SNAP_PIXELS

DRAW_MIN_PIXELS = 4  # batidas mais juntas que isso não são desenhadas
SNAP_MIN_PIXELS = 2 * SNAP_PIXELS  # nem oferecidas ao encaixe (tudo grudaria)
_TICK = QColor(ACCENT)
_LINE = QColor(ACCENT)
_LINE.setAlpha(45)


def typical_gap(frames: list[int]) -> float:
    """Mediana do espaço entre batidas seguidas, em quadros (infinito com menos de duas)."""
    gaps = sorted(b - a for a, b in pairwise(frames) if b > a)
    return gaps[len(gaps) // 2] if gaps else float("inf")


class BeatLayer:
    def __init__(self) -> None:
        self.by_clip: dict[str, tuple[int, ...]] = {}
        self.enabled = True
        self._all: list[int] = []
        self._gap = float("inf")

    def replace_all(self, by_clip: dict[str, tuple[int, ...]]) -> None:
        self.by_clip = dict(by_clip)
        self._all = sorted({f for frames in by_clip.values() for f in frames})
        self._gap = typical_gap(self._all)

    @property
    def frames(self) -> list[int]:
        return self._all

    def _dense(self, pixels_per_frame: float, minimum: float) -> bool:
        return self._gap * pixels_per_frame < minimum

    def snap_points(self, excluded_ids: set[str], pixels_per_frame: float) -> list[int]:
        """Batidas para o encaixe, sem as dos clipes arrastados (não grudam em si mesmas)."""
        if not self.enabled or self._dense(pixels_per_frame, SNAP_MIN_PIXELS):
            return []
        return [
            frame
            for clip_id, frames in self.by_clip.items()
            if clip_id not in excluded_ids
            for frame in frames
        ]

    def paint(
        self, painter: QPainter, geometry: TimelineGeometry, area: QRect, bottom: int
    ) -> None:
        if not self.enabled or self._dense(geometry.pixels_per_frame, DRAW_MIN_PIXELS):
            return
        first, last = geometry.frame_at(area.left()), geometry.frame_at(area.right()) + 1
        visible = self._all[bisect_left(self._all, first) : bisect_right(self._all, last)]
        for frame in visible:
            x = geometry.x_of(frame)
            painter.setPen(QPen(_LINE, 1))
            painter.drawLine(x, RULER_HEIGHT, x, bottom)
            painter.setPen(QPen(_TICK, 2))
            painter.drawLine(x, RULER_HEIGHT - 5, x, RULER_HEIGHT - 1)
