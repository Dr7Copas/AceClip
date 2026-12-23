"""Para onde a imagem corre e quando ela muda de repente, a partir de quadros pequenos em cinza.

A direção é a do **conteúdo** na tela (a câmera virando para a direita leva a imagem para a
esquerda). Cada quadro vira faixas; em cada faixa, a soma das linhas (ou colunas) é comparada
com a de instantes depois, deslocada. Só vale quando a maioria das faixas concorda: um placar
parado ou um personagem andando sozinho não contam como movimento da imagem.
"""

import itertools
from collections.abc import Sequence
from dataclasses import dataclass
from operator import sub
from statistics import median

from app.domain.timeline.adjustments import Direction

WIDTH, HEIGHT = 96, 54
RATE = 30  # quadros por segundo da timeline
LAG = 2  # quadros entre os dois comparados
MIN_SPEED = 0.3  # telas por segundo; abaixo disso a imagem está quase parada
_BANDS = 5
_AGREE = 3  # faixas que precisam concordar
_REACH = 0.2  # maior deslocamento procurado, em parte do lado
_DARK = 20  # bordas pretas não entram na conta
_FLAT = 1.0  # diferença média (0 a 255) abaixo da qual a faixa não mudou
_GAIN = 0.6  # o melhor encaixe precisa errar bem menos que a imagem parada
_JUMP, _JUMP_RATIO = 8.0, 2.5


@dataclass(frozen=True)
class Movement:
    direction: Direction
    speed: float  # telas por segundo


def movement(frames: Sequence[bytes]) -> Movement | None:
    """O movimento da imagem inteira nesses quadros (``WIDTH``×``HEIGHT``, ``RATE`` por
    segundo), ou ``None`` se não há um claro."""
    area = _active_area(frames)
    pairs = range(0, len(frames) - LAG, LAG)
    if area is None or len(pairs) < 2:
        return None
    best: Movement | None = None
    for sideways in (True, False):
        profiles = {i: _profiles(frames[i], area, sideways) for i in range(0, len(frames), LAG)}
        shifts = [_shift(profiles[i], profiles[i + LAG]) for i in pairs]
        moving = [s for s in shifts if s]
        same = [s for s in moving if (s > 0) == (median(moving) > 0)]
        # a maior parte do trecho no mesmo sentido, e quase nada no contrário (tremida)
        if len(same) * 5 < len(shifts) * 3 or (len(moving) - len(same)) * 5 > len(shifts):
            continue
        side = WIDTH if sideways else HEIGHT
        speed = abs(median(same)) / side * RATE / LAG
        if speed < MIN_SPEED or (best is not None and speed <= best.speed):
            continue
        ways = (Direction.RIGHT, Direction.LEFT) if sideways else (Direction.DOWN, Direction.UP)
        best = Movement(ways[0] if same[0] > 0 else ways[1], round(speed, 2))
    return best


def sudden_change(frames: Sequence[bytes]) -> bool:
    """A imagem muda muito mais num instante do que no resto do trecho (explosão, clarão,
    batida, virada seca). Um trecho todo agitado não conta."""
    changes = [
        sum(map(abs, map(sub, a, b))) / len(a)
        for a, b in itertools.pairwise(frames)
        if a and len(a) == len(b)
    ]
    if len(changes) < 4:
        return False
    peak = max(changes)
    return peak >= _JUMP and peak >= _JUMP_RATIO * median(changes)


def _active_area(frames: Sequence[bytes]) -> tuple[int, int, int, int] | None:
    """(esquerda, direita, cima, baixo) sem as bordas pretas."""
    if not frames or any(len(f) != WIDTH * HEIGHT for f in frames):
        return None
    samples = (frames[0], frames[len(frames) // 2], frames[-1])
    columns = [x for x in range(WIDTH) if any(max(f[x::WIDTH]) > _DARK for f in samples)]
    rows = [
        y for y in range(HEIGHT)
        if any(max(f[y * WIDTH : (y + 1) * WIDTH]) > _DARK for f in samples)
    ]  # fmt: skip
    if not columns or not rows:
        return None
    left, right, top, bottom = columns[0], columns[-1] + 1, rows[0], rows[-1] + 1
    if right - left < WIDTH // 4 or bottom - top < HEIGHT // 4:
        return None
    return left, right, top, bottom


def _profiles(frame: bytes, area: tuple[int, int, int, int], sideways: bool) -> list[list[float]]:
    left, right, top, bottom = area
    lines = [frame[y * WIDTH + left : y * WIDTH + right] for y in range(top, bottom)]
    if not sideways:
        lines = [bytes(column) for column in zip(*lines, strict=True)]
    size = len(lines) / _BANDS
    result = []
    for band in range(_BANDS):
        part = lines[round(band * size) : round((band + 1) * size)]
        result.append([sum(values) / len(part) for values in zip(*part, strict=True)])
    return result


def _shift(before: list[list[float]], after: list[list[float]]) -> int:
    """Pontos que a imagem andou entre os dois quadros; 0 se parada ou sem certeza."""
    found = [s for s in map(_band_shift, before, after) if s is not None]
    if len(found) < _AGREE:
        return 0
    middle = round(median(found))
    return middle if sum(abs(s - middle) <= 1 for s in found) >= _AGREE else 0


def _band_shift(before: list[float], after: list[float]) -> int | None:
    length = len(before)
    still = _error(before, after)
    if still < _FLAT:
        return 0 if max(before) - min(before) > 4 * _FLAT else None  # lisa: não diz nada
    reach = max(2, round(length * _REACH))
    errors = {
        d: _error(before[max(0, -d) : length - max(0, d)], after[max(0, d) : length + min(0, d)])
        for d in range(-reach, reach + 1)
    }
    best = min(errors, key=lambda d: (errors[d], abs(d)))
    if best == 0:
        return 0
    others = min(error for d, error in errors.items() if abs(d - best) > 2)
    # um padrão repetido encaixa em vários lugares: não dá para saber
    if errors[best] > _GAIN * still or others < 1.25 * errors[best] + 0.3:
        return None
    return best


def _error(a: Sequence[float], b: Sequence[float]) -> float:
    return sum(map(abs, map(sub, a, b))) / len(a)
