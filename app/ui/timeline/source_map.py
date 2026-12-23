"""Pixels do clipe ↔ segundos do arquivo, em float: aproximação só para desenho."""

from bisect import bisect_right

from app.domain.frame_rate import FrameRate
from app.domain.timeline import Clip
from app.domain.timeline.speed import speed_map


class SourceMap:
    def __init__(self, clip: Clip, frame_rate: FrameRate, pixels_per_frame: float) -> None:
        per_second = float(frame_rate.as_fraction()) * pixels_per_frame
        start = float(clip.source_in)
        if clip.ramp:
            end = max(clip.source_at(clip.end, frame_rate), clip.source_in)
            nodes = speed_map(clip.ramp).nodes(clip.source_in, end)
            self._seconds = [float(source) for source, _screen in nodes]
            self._pixels = [float(screen) * per_second for _source, screen in nodes]
        else:
            self._seconds = [start, start + float(clip.speed)]
            self._pixels = [0.0, per_second]

    def seconds(self, pixel: float) -> float:
        return _line(self._pixels, self._seconds, pixel)

    def pixel(self, seconds: float) -> float:
        return _line(self._seconds, self._pixels, seconds)


def _line(xs: list[float], ys: list[float], x: float) -> float:
    """Pela reta do trecho em que ``x`` está; fora das pontas, a do trecho mais próximo."""
    i = min(max(bisect_right(xs, x) - 1, 0), len(xs) - 2)
    width = xs[i + 1] - xs[i]
    return ys[i] + ((x - xs[i]) * (ys[i + 1] - ys[i]) / width if width else 0.0)
