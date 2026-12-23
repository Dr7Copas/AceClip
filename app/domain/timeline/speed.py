"""Velocidade que muda dentro do clipe (rampa).

Os pontos ficam no tempo do **arquivo**, como os keyframes: dividir ou aparar o clipe não mexe
na curva. Entre dois pontos a mudança é suave; antes do primeiro e depois do último, a
velocidade é a deles.

A curva vira degraus curtos de velocidade constante, com as divisas em microssegundos inteiros:
ir do arquivo para a tela e voltar é exato, e os números não crescem a cada corte."""

from bisect import bisect_right
from dataclasses import dataclass
from fractions import Fraction
from functools import lru_cache
from itertools import pairwise

from app.domain.errors import DomainValidationError
from app.domain.timing import exact_seconds

PERCENT_RANGE = (25, 400)  # os mesmos limites da velocidade constante
MAX_POINTS = 10
STEPS = 32  # degraus entre dois pontos
_MICRO = 1_000_000


@dataclass(frozen=True)
class SpeedPoint:
    time: Fraction  # segundos no arquivo
    percent: int

    def __post_init__(self) -> None:
        object.__setattr__(self, "time", exact_seconds(self.time, "ponto da rampa"))
        low, high = PERCENT_RANGE
        if isinstance(self.percent, bool) or not isinstance(self.percent, int):
            raise DomainValidationError(f"Velocidade da rampa inválida: {self.percent!r}")
        if not low <= self.percent <= high:
            raise DomainValidationError(f"Velocidade da rampa fora de {low}%–{high}%")


Ramp = tuple[SpeedPoint, ...]


def checked_ramp(points: Ramp) -> Ramp:
    points = tuple(points)
    if not all(isinstance(point, SpeedPoint) for point in points):
        raise DomainValidationError("Rampa de velocidade inválida")
    if points and not 2 <= len(points) <= MAX_POINTS:
        raise DomainValidationError(f"Uma rampa tem de 2 a {MAX_POINTS} pontos")
    marks = [_micro(point.time) for point in points]
    if any(b - a < STEPS for a, b in pairwise(marks)):
        raise DomainValidationError("Os pontos da rampa precisam estar em ordem e separados")
    return points


@dataclass(frozen=True)
class SpeedMap:
    """``source[i]`` do arquivo aparece em ``screen[i]`` (microssegundos)."""

    source: tuple[int, ...]
    screen: tuple[int, ...]
    first: Fraction  # velocidade antes do primeiro nó
    last: Fraction

    def to_screen(self, seconds: Fraction) -> Fraction:
        value = seconds * _MICRO
        if value <= self.source[0]:
            return (self.screen[0] + (value - self.source[0]) / self.first) / _MICRO
        if value >= self.source[-1]:
            return (self.screen[-1] + (value - self.source[-1]) / self.last) / _MICRO
        i = bisect_right(self.source, value) - 1
        return (self.screen[i] + (value - self.source[i]) / self._speed(i)) / _MICRO

    def to_source(self, seconds: Fraction) -> Fraction:
        value = seconds * _MICRO
        if value <= self.screen[0]:
            return (self.source[0] + (value - self.screen[0]) * self.first) / _MICRO
        if value >= self.screen[-1]:
            return (self.source[-1] + (value - self.screen[-1]) * self.last) / _MICRO
        i = bisect_right(self.screen, value) - 1
        return (self.source[i] + (value - self.screen[i]) * self._speed(i)) / _MICRO

    def speed_at(self, source: Fraction) -> Fraction:
        value = source * _MICRO
        if value < self.source[0]:
            return self.first
        if value >= self.source[-1]:
            return self.last
        return self._speed(bisect_right(self.source, value) - 1)

    def _speed(self, i: int) -> Fraction:
        return Fraction(self.source[i + 1] - self.source[i], self.screen[i + 1] - self.screen[i])

    def nodes(self, start: Fraction, end: Fraction) -> list[tuple[Fraction, Fraction]]:
        """(arquivo, tela contada de ``start``) nas divisas de [start, end] do arquivo."""
        zero = self.to_screen(start)
        inner = (
            (Fraction(a, _MICRO), Fraction(b, _MICRO) - zero)
            for a, b in zip(self.source, self.screen, strict=True)
            if start * _MICRO < a < end * _MICRO
        )
        return [(start, Fraction(0)), *inner, (end, self.to_screen(end) - zero)]


@lru_cache(maxsize=256)
def speed_map(points: Ramp) -> SpeedMap:
    source, screen = [_micro(points[0].time)], [0]
    for left, right in pairwise(points):
        start, end = _micro(left.time), _micro(right.time)
        steps = 1 if left.percent == right.percent else STEPS
        for n in range(steps):
            share = Fraction(2 * n + 1, 2 * steps)
            eased = share * share * (3 - 2 * share)
            speed = (left.percent + (right.percent - left.percent) * eased) / 100
            edge = start + (end - start) * (n + 1) // steps
            screen.append(screen[-1] + max(1, round((edge - source[-1]) / speed)))
            source.append(edge)
    return SpeedMap(
        tuple(source), tuple(screen), Fraction(points[0].percent, 100),
        Fraction(points[-1].percent, 100),
    )  # fmt: skip


def source_after(start: Fraction, seconds: Fraction, speed: Fraction, ramp: Ramp) -> Fraction:
    """O instante do arquivo ``seconds`` de tela depois de ``start`` (ou antes, se negativo)."""
    if not ramp:
        return start + seconds * speed
    times = speed_map(ramp)
    return times.to_source(times.to_screen(start) + seconds)


def screen_between(start: Fraction, end: Fraction, speed: Fraction, ramp: Ramp) -> Fraction:
    """Segundos de tela entre dois instantes do arquivo."""
    if not ramp:
        return (end - start) / speed
    times = speed_map(ramp)
    return times.to_screen(end) - times.to_screen(start)


def _micro(seconds: Fraction) -> int:
    return round(seconds * _MICRO)
