"""Onde há silêncio, a partir dos níveis de áudio da forma de onda (sem FFmpeg).

Os níveis vêm em bytes: 0 = -48 dB ou menos, 255 = 0 dB, aproximados (cerca de 4 dB abaixo
do pico).
"""

import re
from dataclasses import dataclass

from app.domain.errors import DomainValidationError

LEVEL_RANGE_DB = 48
MIN_THRESHOLD_DB, MAX_THRESHOLD_DB = -45, -15
MIN_SILENCE_MS, MAX_SILENCE_MS = 200, 5000
MAX_MARGIN_MS = 1000
_JOIN_SECONDS = 0.2  # sons mais próximos que isso contam como um só
_CLICK_SECONDS = 0.08  # som isolado mais curto que isso (clique de mouse) não é fala


@dataclass(frozen=True)
class SilenceSettings:
    threshold_db: int = -35  # abaixo disso é silêncio
    min_silence_ms: int = 600
    margin_ms: int = 150  # folga antes e depois de cada som

    def __post_init__(self) -> None:
        for name, value, low, high in (
            ("Limite de volume", self.threshold_db, MIN_THRESHOLD_DB, MAX_THRESHOLD_DB),
            ("Duração mínima", self.min_silence_ms, MIN_SILENCE_MS, MAX_SILENCE_MS),
            ("Folga", self.margin_ms, 0, MAX_MARGIN_MS),
        ):
            if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
                raise DomainValidationError(f"{name} inválido: {value!r}")


def sound_intervals(levels: bytes, threshold_db: int, per_second: int) -> list[tuple[float, float]]:
    """Trechos com som, em segundos do arquivo."""
    limit = max(1, min(255, round(255 * (1 + threshold_db / LEVEL_RANGE_DB))))
    loud = levels.translate(bytes(1 if value >= limit else 0 for value in range(256)))
    joined: list[list[int]] = []
    for match in re.finditer(b"\x01+", loud):
        if joined and match.start() - joined[-1][1] < _JOIN_SECONDS * per_second:
            joined[-1][1] = match.end()
        else:
            joined.append([match.start(), match.end()])
    shortest = _CLICK_SECONDS * per_second
    return [(a / per_second, b / per_second) for a, b in joined if b - a >= shortest]


def merged(intervals: list[tuple[float, float]]) -> list[tuple[float, float]]:
    result: list[tuple[float, float]] = []
    for start, end in sorted(intervals):
        if result and start <= result[-1][1]:
            result[-1] = (result[-1][0], max(end, result[-1][1]))
        else:
            result.append((start, end))
    return result


def silent_gaps(
    covered: list[tuple[float, float]],
    sounds: list[tuple[float, float]],
    min_length: float,
    margin: float,
) -> list[tuple[float, float]]:
    """O que está em ``covered`` e fora de ``sounds``, com pelo menos ``min_length``. A
    folga só é tirada do lado em que há som: silêncio no começo ou no fim sai inteiro."""
    sounds = merged(sounds)
    gaps = []
    index = 0
    for start, end in merged(covered):
        while index < len(sounds) and sounds[index][1] <= start:
            index += 1
        position, after_sound = start, index > 0 and sounds[index - 1][1] == start
        current = index
        while position < end:
            following = sounds[current] if current < len(sounds) else None
            stop = min(end, following[0]) if following else end
            if stop - position >= min_length:
                low = position + (margin if after_sound else 0)
                high = stop - (margin if following and following[0] <= end else 0)
                if high > low:
                    gaps.append((low, high))
            if following is None or following[0] >= end:
                break
            position, after_sound = max(position, following[1]), True
            current += 1
    return gaps
