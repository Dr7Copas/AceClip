"""Andamento por autocorrelação do sinal de ataque, global e por janelas."""

import math
import operator
from collections.abc import Callable, Sequence

from app.domain.music.levels import frame_seconds

MIN_BPM = 60
MAX_BPM = 200
PREFERRED_BPM = 120.0
PREFERENCE_OCTAVES = 1.0
DOUBLE_PERIOD_WEIGHT = 0.5
WINDOW_SECONDS = 8.0
WINDOW_STEP_SECONDS = 2.0
LOCAL_OCTAVES = 0.5


def bpm_of(period_frames: float) -> float:
    return 60 / (period_frames * frame_seconds())


def period_of(bpm: float) -> float:
    return 60 / (bpm * frame_seconds())


def best_period(
    envelope: Sequence[float],
    preferred_bpm: float = PREFERRED_BPM,
    octaves: float = PREFERENCE_OCTAVES,
) -> float:
    """Período (em quadros, fracionário) mais provável entre ``MIN_BPM`` e ``MAX_BPM``."""
    h = frame_seconds()
    shortest = int(60 / MAX_BPM / h)
    longest = int(60 / MIN_BPM / h) + 2
    mean = sum(envelope) / len(envelope) if envelope else 0.0
    x = [v - mean for v in envelope]
    ac: dict[int, float] = {}
    for lag in range(shortest - 1, 2 * longest + 2):
        size = len(x) - lag
        ac[lag] = sum(map(operator.mul, x, x[lag:])) / size if size > 0 else 0.0

    def weighted(lag: int) -> float:
        bpm = 60 / (lag * h)
        w = math.exp(-0.5 * (math.log2(bpm / preferred_bpm) / octaves) ** 2)
        return w * (ac[lag] + DOUBLE_PERIOD_WEIGHT * ac.get(2 * lag, 0.0))

    best = max(range(shortest, longest), key=weighted)
    a, b, c = ac[best - 1], ac[best], ac[best + 1]
    curvature = a - 2 * b + c
    shift = 0.5 * (a - c) / curvature if curvature else 0.0
    return best + max(-0.5, min(0.5, shift))


def local_periods(
    envelope: Sequence[float],
    global_period: float,
    check_cancelled: Callable[[], None] = lambda: None,
) -> tuple[list[float], list[tuple[int, float]]]:
    """Período em cada quadro (janelas de 8 s a cada 2 s, interpolado entre os centros) e os
    centros medidos ``(quadro, período)``."""
    n = len(envelope)
    h = frame_seconds()
    width, step = int(WINDOW_SECONDS / h), int(WINDOW_STEP_SECONDS / h)
    preferred = bpm_of(global_period)
    centers: list[tuple[int, float]] = []
    for start in range(0, max(1, n - width + 1), step):
        check_cancelled()
        period = best_period(envelope[start : start + width], preferred, LOCAL_OCTAVES)
        centers.append((start + width // 2, period))
    periods = [0.0] * n
    k = 0
    for i in range(n):
        if i <= centers[0][0]:
            periods[i] = centers[0][1]
        elif i >= centers[-1][0]:
            periods[i] = centers[-1][1]
        else:
            while centers[k + 1][0] < i:
                k += 1
            (a, pa), (b, pb) = centers[k], centers[k + 1]
            periods[i] = pa + (pb - pa) * (i - a) / (b - a)
    return periods, centers
