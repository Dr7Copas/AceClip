"""Golpe de zoom e tremida: valores de enquadramento quadro a quadro (só contas).

A tremida nunca mostra borda preta nova: ganha o zoom que falta para a imagem continuar
cobrindo a tela, e um eixo que já tem bordas não treme. O movimento é sempre o mesmo para as
mesmas escolhas (sem sorteio), então recalcular não muda nada.
"""

from bisect import bisect_left
from collections.abc import Sequence
from dataclasses import dataclass
from itertools import accumulate
from math import ceil, cos, floor, log10, sin
from statistics import median

from app.domain.errors import DomainValidationError
from app.domain.silence import LEVEL_RANGE_DB
from app.domain.timeline.adjustments import ZOOM_RANGE

SHAKE_STEP_SECONDS = 1 / 15  # uma mudança de direção
ATTACK_SECONDS = 0.07  # subida do zoom antes de um som forte
MIN_EVENT_SECONDS = 0.15  # num resto de clipe menor que isso não há efeito
_TURN = 2.4  # radianos entre direções seguidas: quase opostas, sem repetir
_SLACK = 0.004  # folga (da tela) para arredondamentos de tamanho e posição
_SPEECH_DB = -40  # abaixo disso não entra na conta do volume normal
_LOUD_WINDOW_SECONDS = 0.2


@dataclass(frozen=True)
class MotionSettings:
    zoom_percent: int = 15  # quanto a imagem cresce no pico; 0 = sem zoom
    shake: int = 0  # 1 a 10; 0 = sem tremida
    duration_ms: int = 500

    def __post_init__(self) -> None:
        for name, value, low, high in (
            ("Zoom", self.zoom_percent, 0, 100),
            ("Tremida", self.shake, 0, 10),
            ("Duração", self.duration_ms, 200, 3000),
        ):
            if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
                raise DomainValidationError(f"{name} inválido: {value!r}")

    @property
    def amplitude(self) -> float:
        """Maior deslocamento da tremida, em parte do lado menor da tela."""
        return self.shake * 0.004


@dataclass(frozen=True)
class Framing:
    """Enquadramento fixo de um clipe. ``width`` e ``height``: tamanho da imagem encaixada
    (zoom 100%) em partes da tela."""

    width: float
    height: float
    zoom: int
    focus_x: int
    focus_y: int


@dataclass(frozen=True)
class FramingKey:
    frame: int  # a partir do início do efeito
    zoom: int
    focus_x: int
    focus_y: int


def fitted(source: tuple[int, int], canvas: tuple[int, int]) -> tuple[float, float]:
    fit = min(canvas[0] / source[0], canvas[1] / source[1])
    return source[0] * fit / canvas[0], source[1] * fit / canvas[1]


def pulse(
    framing: Framing,
    settings: MotionSettings,
    canvas: tuple[int, int],
    length: int,
    attack: int,
    fps: float,
) -> tuple[list[FramingKey], bool]:
    """Os keyframes de um efeito de ``length`` quadros, e se o zoom foi limitado.

    Com ``attack`` 0 (corte) começa no pico; senão sobe do normal até o pico em ``attack``
    quadros. Termina sempre no enquadramento do clipe."""
    fall = length - attack
    step = max(1, round(SHAKE_STEP_SECONDS * fps)) if settings.shake else max(1, ceil(fall / 4))
    smaller = min(canvas)
    reach = settings.amplitude * smaller
    keys = [_base(framing, 0)] if attack else []
    limited = False
    for number, offset in enumerate(range(0, fall, step)):
        left = 1 - offset / fall
        wanted = framing.zoom * (1 + settings.zoom_percent / 100 * left * left)
        angle = 0.6 + number * _TURN
        moves = (cos(angle) * reach * left / canvas[0], sin(angle) * reach * left / canvas[1])
        moves = tuple(
            move if _covers(size, framing.zoom, focus) else 0.0
            for move, size, focus in zip(
                moves, (framing.width, framing.height), (framing.focus_x, framing.focus_y),
                strict=True,
            )
        )  # fmt: skip
        for move, size, focus in (
            (moves[0], framing.width, framing.focus_x),
            (moves[1], framing.height, framing.focus_y),
        ):
            if move:
                side = min(focus, 1000 - focus) / 1000
                wanted = max(wanted, 100 * (0.5 + abs(move) + _SLACK) / (side * size))
        limited = limited or wanted > ZOOM_RANGE[1]
        zoom = min(ZOOM_RANGE[1], ceil(wanted - 1e-9))
        keys.append(
            FramingKey(
                attack + offset, zoom,
                _moved(framing.focus_x, moves[0], framing.width, zoom),
                _moved(framing.focus_y, moves[1], framing.height, zoom),
            )
        )  # fmt: skip
    keys.append(_base(framing, length))
    return keys, limited


def _base(framing: Framing, frame: int) -> FramingKey:
    return FramingKey(frame, framing.zoom, framing.focus_x, framing.focus_y)


def _covers(size: float, zoom: int, focus: int) -> bool:
    """A imagem chega às duas bordas desse eixo (foco em inteiros: tolera o arredondamento)."""
    extent = size * zoom / 100
    return min(focus, 1000 - focus) / 1000 * extent >= 0.5 - 1e-3


def _moved(focus: int, move: float, size: float, zoom: int) -> int:
    if not move:
        return focus
    extent = size * zoom / 100
    low = ceil(1000 * (0.5 + _SLACK / 2) / extent)
    high = 1000 - low
    if low > high:
        return focus
    return max(low, min(high, round(focus + 1000 * move / extent)))


def spaced(frames: list[tuple[int, bool]], gap: int) -> list[tuple[int, bool]]:
    """Os momentos ``(quadro, é corte)`` em ordem, com pelo menos ``gap`` quadros entre eles;
    no mesmo quadro, vale o corte."""
    result: list[tuple[int, bool]] = []
    for frame, is_cut in sorted(set(frames), key=lambda item: (item[0], not item[1])):
        if not result or frame - result[-1][0] >= gap:
            result.append((frame, is_cut))
    return result


def clear_of(
    frames: list[tuple[int, bool]], taken: Sequence[int], gap: int
) -> list[tuple[int, bool]]:
    """Os momentos a pelo menos ``gap`` quadros de todos os de ``taken`` (em ordem)."""
    result = []
    for frame, is_cut in frames:
        at = bisect_left(taken, frame)
        if all(abs(other - frame) >= gap for other in taken[max(0, at - 1) : at + 1]):
            result.append((frame, is_cut))
    return result


def loud_moments(
    spans: list[tuple[bytes, float, float]], per_second: int, above_db: int
) -> list[list[float]]:
    """Para cada ``(níveis, início, fim)`` em segundos do arquivo, onde o som passa
    ``above_db`` acima do volume normal (a mediana de todos os trechos juntos)."""
    events = loud_events(spans, per_second, above_db)
    return [[seconds for seconds, _above in span] for span in events]


def loud_events(
    spans: list[tuple[bytes, float, float]], per_second: int, above_db: int
) -> list[list[tuple[float, float]]]:
    """Como ``loud_moments``, com o quanto cada som chega acima do normal, em dB."""
    width = max(1, round(_LOUD_WINDOW_SECONDS * per_second))
    hop = max(1, width // 4)
    powers = [10 ** ((value / 255 - 1) * LEVEL_RANGE_DB / 10) for value in range(256)]
    windows: list[list[tuple[int, float]]] = []
    for levels, start, end in spans:
        first, last = max(0, floor(start * per_second)), min(len(levels), ceil(end * per_second))
        total = [0.0, *accumulate(powers[value] for value in levels[first:last])]
        windows.append(
            [(first + i, (total[i + width] - total[i]) / width)
             for i in range(0, len(total) - width, hop)]
        )  # fmt: skip
    quiet = 10 ** (_SPEECH_DB / 10)
    heard = [power for span in windows for _index, power in span if power > quiet]
    if not heard:
        return [[] for _ in spans]
    normal = median(heard)
    limit = normal * 10 ** (above_db / 10)
    found = []
    for (levels, _start, _end), span in zip(spans, windows, strict=True):
        moments, inside = [], False
        for index, power in span:
            if power >= limit and not inside:
                # o começo exato: a primeira amostra forte dentro da janela
                strong = next(
                    (i for i in range(index, index + width) if powers[levels[i]] >= limit), index
                )
                moments.append([strong / per_second, power])
            inside = power >= limit
            if inside:
                moments[-1][1] = max(moments[-1][1], power)
        found.append([(at, 10 * log10(power / normal)) for at, power in moments])
    return found
