"""Para onde a imagem corre e quando ela muda de repente, a partir de quadros pequenos em cinza.

A direção é a do **conteúdo** na tela (a câmera virando para a direita leva a imagem para a
esquerda). A tela é dividida em blocos, e cada um é procurado perto dali no quadro seguinte. Só
vale quando boa parte dos blocos anda junto e do mesmo jeito: o placar parado de um jogo não
esconde o movimento, e um personagem andando sozinho não conta.
"""

from collections.abc import Sequence
from dataclasses import dataclass
from itertools import pairwise
from operator import sub
from statistics import median

from app.domain.timeline.adjustments import Direction

WIDTH, HEIGHT = 96, 54
RATE = 30  # quadros por segundo da timeline
LAG = 2  # quadros entre os dois comparados
MIN_SPEED = 0.3  # telas por segundo; abaixo disso a imagem está quase parada
_BLOCK = (14, 12)
_STEP = (13, 11)
_REACH = (18, 8)  # maior deslocamento procurado, em pontos
_DARK = 20  # bordas pretas não entram na conta
_TEXTURE = 25  # um bloco liso encaixa em qualquer lugar
_GAIN = 0.6  # o melhor encaixe precisa errar bem menos que o bloco parado
_TOGETHER = 0.4  # parte dos blocos que precisa andar junto
_FEWEST = 4
_JUMP, _JUMP_RATIO = 8.0, 2.5
Shift = tuple[int, int]


@dataclass(frozen=True)
class Movement:
    direction: Direction
    speed: float  # telas por segundo


@dataclass(frozen=True)
class PictureMotion:
    """O que um trecho curto mostrou."""

    movement: Movement | None = None
    sudden: bool = False


def measure(frames: Sequence[bytes], direction: bool = True) -> PictureMotion:
    """Dezenas de milésimos de segundo por trecho: chamar em background.
    ``direction=False`` pula a conta demorada."""
    return PictureMotion(movement(frames) if direction else None, sudden_change(frames))


def movement(frames: Sequence[bytes]) -> Movement | None:
    """O movimento da imagem inteira nesses quadros (``WIDTH``×``HEIGHT``, ``RATE`` por
    segundo), ou ``None`` se não há um claro."""
    area = _active_area(frames)
    pairs = range(0, len(frames) - LAG, LAG)
    if area is None or len(pairs) < 2:
        return None
    shifts = [_shift(frames[i], frames[i + LAG], area) for i in pairs]
    moving = [s for s in shifts if s is not None]
    if len(moving) * 5 < len(shifts) * 3:
        return None
    across, down = (median(s[axis] for s in moving) for axis in (0, 1))
    sideways = abs(across) / WIDTH >= abs(down) / HEIGHT
    main, side = (across, WIDTH) if sideways else (down, HEIGHT)
    speed = abs(main) / side * RATE / LAG
    # quase nada no sentido contrário: vai e volta é tremida, não direção
    against = sum(s[0 if sideways else 1] * main < 0 for s in moving)
    if speed < MIN_SPEED or abs(main) < 1.5 or against * 5 > len(shifts):
        return None
    ways = (Direction.RIGHT, Direction.LEFT) if sideways else (Direction.DOWN, Direction.UP)
    return Movement(ways[0] if main > 0 else ways[1], round(speed, 2))


def sudden_change(frames: Sequence[bytes]) -> bool:
    """A imagem muda muito mais num instante do que no resto do trecho (explosão, clarão,
    batida, virada seca). Um trecho todo agitado não conta."""
    changes = [
        sum(map(abs, map(sub, a, b))) / len(a)
        for a, b in pairwise(frames)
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


def _shift(before: bytes, after: bytes, area: tuple[int, int, int, int]) -> Shift | None:
    """Pontos que a imagem andou entre os dois quadros; ``None`` se parada ou sem certeza."""
    left, right, top, bottom = area
    votes: list[Shift] = []
    blocks = 0
    for y in range(top, bottom - _BLOCK[1] + 1, _STEP[1]):
        for x in range(left, right - _BLOCK[0] + 1, _STEP[0]):
            patch = _patch(before, x, y)
            if max(patch) - min(patch) < _TEXTURE:
                continue
            blocks += 1
            found = _search(patch, after, x, y, area)
            if found is not None:
                votes.append(found)
    if len(votes) < _FEWEST:
        return None
    # o voto com mais companhia: dois movimentos diferentes não viram uma média
    centre = max(votes, key=lambda v: sum(_near(v, other) for other in votes))
    together = [v for v in votes if _near(centre, v)]
    if len(together) < max(_FEWEST, _TOGETHER * blocks):
        return None
    return round(median(v[0] for v in together)), round(median(v[1] for v in together))


def _search(
    patch: bytes, after: bytes, x: int, y: int, area: tuple[int, int, int, int]
) -> Shift | None:
    """Para onde o bloco foi; ``None`` se ficou parado ou encaixa em mais de um lugar."""
    left, right, top, bottom = area
    still = _error(patch, _patch(after, x, y))
    if still < 2:
        return None
    errors: dict[Shift, float] = {}
    for dy in range(max(-_REACH[1], top - y), min(_REACH[1], bottom - _BLOCK[1] - y) + 1):
        for dx in range(max(-_REACH[0], left - x), min(_REACH[0], right - _BLOCK[0] - x) + 1):
            errors[dx, dy] = _error(patch, _patch(after, x + dx, y + dy))
    best = min(errors, key=errors.__getitem__)
    if best == (0, 0) or errors[best] > _GAIN * still:
        return None
    others = min((e for s, e in errors.items() if not _near(best, s, 2)), default=255.0)
    return best if others >= 1.15 * errors[best] + 0.3 else None  # padrão repetido


def _patch(frame: bytes, x: int, y: int) -> bytes:
    """Linha sim, linha não: metade da conta, quase o mesmo resultado."""
    width = _BLOCK[0]
    return b"".join(
        frame[start : start + width]
        for start in range(y * WIDTH + x, (y + _BLOCK[1]) * WIDTH + x, 2 * WIDTH)
    )


def _near(a: Shift, b: Shift, reach: int = 1) -> bool:
    return abs(a[0] - b[0]) <= reach and abs(a[1] - b[1]) <= reach


def _error(a: bytes, b: bytes) -> float:
    return sum(map(abs, map(sub, a, b))) / len(a)
