"""Conversão entre quadros e pixels (sem Qt).

Toda posição é calculada a partir do quadro inteiro, nunca somando larguras em ``float``.
"""

from dataclasses import dataclass, replace
from math import floor

HEADER_WIDTH = 96  # coluna com o nome e os botões das trilhas
RULER_HEIGHT = 24
TRACK_HEIGHT = 48
EDGE_GRIP = 6  # pixels de cada borda do clipe que aparam em vez de mover

MIN_PIXELS_PER_FRAME = 0.01
MAX_PIXELS_PER_FRAME = 24.0
DEFAULT_PIXELS_PER_FRAME = 0.5
ZOOM_STEP = 1.5
MAX_CONTENT_WIDTH = 1_000_000  # limite seguro para um widget do Qt


@dataclass(frozen=True)
class TimelineGeometry:
    pixels_per_frame: float = DEFAULT_PIXELS_PER_FRAME

    def x_of(self, frame: int) -> int:
        return HEADER_WIDTH + floor(frame * self.pixels_per_frame)

    def frame_at(self, x: float) -> int:
        """Quadro na posição ``x`` (nunca negativo)."""
        return max(0, floor((x - HEADER_WIDTH) / self.pixels_per_frame))

    def frames_for(self, pixels: float) -> int:
        """Deslocamento em quadros equivalente a um deslocamento em pixels."""
        return round(pixels / self.pixels_per_frame)

    def zoomed(self, steps: int, duration: int) -> "TimelineGeometry":
        limit = MAX_PIXELS_PER_FRAME
        if duration > 0:
            limit = min(limit, MAX_CONTENT_WIDTH / duration)
        value = self.pixels_per_frame * ZOOM_STEP**steps
        return replace(self, pixels_per_frame=max(MIN_PIXELS_PER_FRAME, min(value, limit)))

    def fitted(self, duration: int, width: int) -> "TimelineGeometry":
        """Afasta o zoom até ``duration`` caber em ``width`` pixels (nunca aproxima)."""
        usable = width - HEADER_WIDTH - 40
        if duration <= 0 or usable <= 0 or duration * self.pixels_per_frame <= usable:
            return self
        return replace(self, pixels_per_frame=max(MIN_PIXELS_PER_FRAME, usable / duration))

    def tick_step(self, frames_per_second: int, min_spacing: int = 80) -> int:
        """Intervalo entre marcas da régua, em quadros, para os textos não se sobreporem."""
        for seconds in (0, 1, 2, 5, 10, 15, 30, 60, 120, 300, 600, 1800, 3600):
            step = max(1, seconds * frames_per_second)
            if step * self.pixels_per_frame >= min_spacing:
                return step
        return 7200 * frames_per_second
