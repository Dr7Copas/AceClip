"""Volume da música e da voz a partir de onde há fala (só contas, em quadros e decibéis).

Uma curva é uma lista de pontos ``(quadro, valor)`` em ordem; entre dois pontos o valor muda em
linha reta e, fora deles, vale o mais próximo: a mesma regra dos keyframes.
"""

from bisect import bisect_right
from dataclasses import dataclass
from math import log10
from statistics import median

from app.domain.errors import DomainValidationError
from app.domain.silence import (
    LEVEL_RANGE_DB,
    MAX_THRESHOLD_DB,
    MIN_THRESHOLD_DB,
    merged,
    sound_intervals,
)

Curve = list[tuple[int, float]]
LEVEL_TARGET_RANGE = (-40, -6)  # dB, na mesma escala aproximada da forma de onda
GAIN_RANGE = (25, 200)  # % do volume: de -12 a +6 dB (200 é o máximo de um clipe)
_JOIN_PHRASE_SECONDS = 0.4
_SHORT_PHRASE_SECONDS = 0.3  # uma tosse não define o volume da frase


@dataclass(frozen=True)
class DuckSettings:
    amount_db: int = 12
    down_ms: int = 300
    up_ms: int = 600
    pause_ms: int = 1000  # pausas mais curtas que isso não trazem a música de volta

    def __post_init__(self) -> None:
        for name, value, low, high in (
            ("Quanto abaixar", self.amount_db, 3, 40),
            ("Tempo para abaixar", self.down_ms, 50, 2000),
            ("Tempo para voltar", self.up_ms, 50, 3000),
            ("Pausa", self.pause_ms, 200, 10_000),
        ):
            if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
                raise DomainValidationError(f"{name} inválido: {value!r}")


def check_threshold(threshold_db: int) -> None:
    if not MIN_THRESHOLD_DB <= threshold_db <= MAX_THRESHOLD_DB:
        raise DomainValidationError(f"Limite de volume inválido: {threshold_db!r}")


def join_close(ranges: list[tuple[int, int]], gap: int) -> list[tuple[int, int]]:
    """Junta trechos separados por menos de ``gap``."""
    result: list[tuple[int, int]] = []
    for start, end in merged(ranges):
        if result and start - result[-1][1] < gap:
            result[-1] = (result[-1][0], max(end, result[-1][1]))
        else:
            result.append((start, end))
    return result


def ducking(
    speech: list[tuple[int, int]], settings: DuckSettings, fps: float
) -> tuple[list[tuple[int, int]], Curve]:
    """Onde a música fica baixa e a curva em % do volume dela. A descida termina quando a
    fala começa."""
    down = max(1, round(settings.down_ms / 1000 * fps))
    up = max(1, round(settings.up_ms / 1000 * fps))
    # a pausa precisa caber a subida e a descida, senão as rampas se cruzariam
    phrases = join_close(speech, max(round(settings.pause_ms / 1000 * fps), up + down))
    low = 100 * 10 ** (-settings.amount_db / 20)
    curve: Curve = []
    for start, end in phrases:
        curve += [(start - down, 100.0), (start, low), (end, low), (end + up, 100.0)]
    return phrases, _in_order(curve)


def _in_order(curve: Curve) -> Curve:
    return sorted(dict(curve).items())


def value_on(curve: Curve, frame: int) -> float:
    index = bisect_right(curve, frame, key=lambda point: point[0])
    if index == 0 or index == len(curve):
        return curve[min(index, len(curve) - 1)][1]
    (x0, y0), (x1, y1) = curve[index - 1], curve[index]
    return y0 + (y1 - y0) * (frame - x0) / (x1 - x0)


def clipped(curve: Curve, start: int, end: int) -> Curve:
    """Os pontos que fazem a mesma curva em [start, end]; um só, se ela não muda ali."""
    if not curve:
        return []
    inside = [point for point in curve if start < point[0] < end]
    first, last = (start, value_on(curve, start)), (end, value_on(curve, end))
    if not inside:
        return [first] if first[1] == last[1] else [first, last]
    before = [first] if first[1] != inside[0][1] else []
    after = [last] if last[1] != inside[-1][1] else []
    return [*before, *inside, *after]


@dataclass(frozen=True)
class Phrase:
    start: float  # segundos do arquivo
    end: float
    level_db: float


def phrases_in(
    levels: bytes, per_second: int, threshold_db: int, start: float, end: float
) -> list[Phrase]:
    """Frases entre ``start`` e ``end`` do arquivo e o nível médio (em potência) de cada uma,
    contando só o que passa do limite."""
    spoken = [
        (max(a, start), min(b, end))
        for a, b in sound_intervals(levels, threshold_db, per_second)
        if b > start and a < end
    ]
    joined: list[tuple[float, float]] = []
    for a, b in spoken:
        if joined and a - joined[-1][1] < _JOIN_PHRASE_SECONDS:
            joined[-1] = (joined[-1][0], b)
        else:
            joined.append((a, b))
    limit = 255 * (1 + threshold_db / LEVEL_RANGE_DB)
    found = []
    for a, b in joined:
        loud = [v for v in levels[int(a * per_second) : int(b * per_second)] if v >= limit]
        if b - a >= _SHORT_PHRASE_SECONDS and loud:
            power = sum(10 ** (_decibels(value) / 10) for value in loud) / len(loud)
            found.append(Phrase(a, b, 10 * log10(power)))
    return found


def _decibels(value: int) -> float:
    return (value / 255 - 1) * LEVEL_RANGE_DB


def suggested_target(levels_db: list[float]) -> int:
    """O nível do meio: baixa as frases altas e levanta as baixas."""
    low, high = LEVEL_TARGET_RANGE
    return max(low, min(high, round(median(levels_db))))


def gain_for(level_db: float, target_db: float) -> tuple[float, bool]:
    """Volume em % e se a frase continuará baixa por causa do limite de 200%."""
    wanted = 100 * 10 ** ((target_db - level_db) / 20)
    low, high = GAIN_RANGE
    return max(low, min(high, wanted)), wanted > high


def leveling(phrases: list[tuple[int, int, float]], ramp: int) -> Curve:
    """``(início, fim, volume)`` em quadros: cada frase com o seu volume, mudando na pausa
    logo antes da seguinte."""
    curve: Curve = []
    previous_end = None
    for start, end, volume in phrases:
        if previous_end is not None:
            start = max(start, previous_end + 1)
            before = curve[-1][1]
            curve.append((max(previous_end, start - ramp), before))
        end = max(end, start + 1)
        curve += [(start, volume), (end, volume)]
        previous_end = end
    return _in_order(curve)
