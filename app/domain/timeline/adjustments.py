"""Ajustes de um clipe: velocidade, valores animáveis (volume, cor e enquadramento) e
transições.

Unidades inteiras, iguais às da interface: volume em porcentagem; brilho, contraste e
saturação de -100 a 100 (0 = sem mudança). Keyframes ficam presos ao **instante do
arquivo de origem** (segundos exatos): aparar, dividir e mover não os deslocam.
"""

from bisect import bisect_left, bisect_right
from dataclasses import dataclass
from enum import StrEnum
from fractions import Fraction
from math import ceil

from app.domain.errors import DomainValidationError
from app.domain.timing import exact_seconds

MIN_SPEED = Fraction(1, 4)
MAX_SPEED = Fraction(4)
VOLUME_RANGE = (0, 200)
COLOR_RANGE = (-100, 100)
# Enquadramento: zoom em % sobre o encaixe (100 = imagem inteira na tela, como sempre foi);
# até 400% (um 16:9 cobrindo uma tela vertical pede ~316%). Foco: ponto da imagem original
# que fica no centro da tela, em décimos de % da largura/altura (500 = centro).
ZOOM_RANGE = (10, 400)
FOCUS_RANGE = (0, 1000)


class Interpolation(StrEnum):
    LINEAR = "linear"
    HOLD = "hold"  # mantém o valor até o próximo keyframe


class TransitionKind(StrEnum):
    FADE = "fade"  # um clipe esmaece no outro
    WIPE = "wipe"
    SLIDE = "slide"
    # Etapa 6.4 (formato v7)
    FADE_BLACK = "fade_black"  # passa pelo preto
    FLASH = "flash"  # passa pelo branco
    ZOOM = "zoom"  # o primeiro cresce até sumir no segundo
    PIXELATE = "pixelate"
    CIRCLE = "circle"  # o segundo abre num círculo do centro
    BLUR = "blur"  # desfoque horizontal
    # Etapa 9.11 (formato v10)
    WHIP = "whip"  # chicote
    SPIN = "spin"  # esquerda (ou cima) = anti-horário; direita (ou baixo) = horário
    GLITCH = "glitch"
    RGB_SPLIT = "rgb_split"
    LIGHT = "light"  # faixa de luz que atravessa a tela
    DISTORT = "distort"
    # Etapa 9.25 (formato v12)
    GRAY = "gray"  # passa pelo preto e branco
    DISSOLVE = "dissolve"  # troca ponto a ponto
    CIRCLE_CLOSE = "circle_close"
    CLOCK = "clock"  # varre como um ponteiro
    DIAGONAL = "diagonal"
    DOORS_OPEN = "doors_open"
    DOORS_CLOSE = "doors_close"
    SQUEEZE = "squeeze"
    WINDOW = "window"  # um retângulo fecha e abre
    SMOOTH = "smooth"  # como "wipe", com a borda suave
    COVER = "cover"  # o segundo entra por cima
    REVEAL = "reveal"  # o primeiro sai de cima
    WIND = "wind"
    BLINDS = "blinds"
    PUNCH = "punch"  # zoom rápido
    SHAKE = "shake"
    FLIP = "flip"
    TV_OFF = "tv_off"
    SPLIT = "split"
    FILM_BURN = "film_burn"
    DIAMOND = "diamond"
    HEART = "heart"
    STAR = "star"
    CHECKER = "checker"
    DOTS = "dots"
    SPIRAL = "spiral"
    LIQUID = "liquid"
    INK = "ink"

    @property
    def directional(self) -> bool:
        """Os outros gravam ``LEFT`` e a ignoram."""
        return self in (
            TransitionKind.WIPE, TransitionKind.SLIDE, TransitionKind.WHIP,
            TransitionKind.SPIN, TransitionKind.LIGHT, TransitionKind.SMOOTH,
            TransitionKind.COVER, TransitionKind.REVEAL, TransitionKind.WIND,
            TransitionKind.BLINDS, TransitionKind.LIQUID,
        )  # fmt: skip


class Direction(StrEnum):
    LEFT = "left"
    RIGHT = "right"
    UP = "up"
    DOWN = "down"


@dataclass(frozen=True)
class Keyframe:
    time: Fraction  # segundos no arquivo de origem
    value: int
    interpolation: Interpolation = Interpolation.LINEAR

    def __post_init__(self) -> None:
        object.__setattr__(self, "time", exact_seconds(self.time, "keyframe"))
        _require_int("keyframe", self.value)
        if not isinstance(self.interpolation, Interpolation):
            raise DomainValidationError(f"Interpolação inválida: {self.interpolation!r}")


@dataclass(frozen=True)
class AnimatedValue:
    """Valor fixo (``base``) ou animado (``keyframes`` em ordem de tempo).

    Com keyframes, são eles que valem e ``base`` fica só guardado (é o valor se forem
    removidos): antes do primeiro vale o primeiro, depois do último vale o último. A
    ``interpolation`` de um keyframe descreve o trecho que **sai** dele até o próximo."""

    base: int
    keyframes: tuple[Keyframe, ...] = ()

    def __post_init__(self) -> None:
        _require_int("valor", self.base)
        keyframes = tuple(self.keyframes)
        times = [keyframe.time for keyframe in keyframes]
        if times != sorted(times) or len(times) != len(set(times)):
            raise DomainValidationError("Keyframes precisam estar em ordem e sem repetir tempo")
        object.__setattr__(self, "keyframes", keyframes)

    @property
    def animated(self) -> bool:
        return bool(self.keyframes)

    def value_at(self, time: Fraction) -> Fraction:
        """Valor no instante ``time`` do arquivo de origem (regra única para preview,
        exportação e painel)."""
        keys = self.keyframes
        if not keys:
            return Fraction(self.base)
        if time <= keys[0].time:
            return Fraction(keys[0].value)
        if time >= keys[-1].time:
            return Fraction(keys[-1].value)
        # busca binária: a forma de onda pergunta centenas de vezes por pintura
        index = bisect_right(keys, time, key=lambda keyframe: keyframe.time)
        left, right = keys[index - 1], keys[index]
        if left.interpolation is Interpolation.HOLD:
            return Fraction(left.value)
        share = (time - left.time) / (right.time - left.time)
        return left.value + (right.value - left.value) * share

    def within(self, start: Fraction, end: Fraction) -> "AnimatedValue":
        """Só os keyframes que decidem o valor em [start, end] (um clipe dividido leva os do
        arquivo inteiro)."""
        times = [keyframe.time for keyframe in self.keyframes]
        first = max(0, bisect_right(times, start) - 1)
        last = bisect_left(times, end) + 1
        return AnimatedValue(self.base, self.keyframes[first : max(last, first + 1)])

    def keyframe_at(self, time: Fraction) -> Keyframe | None:
        return next((k for k in self.keyframes if k.time == time), None)

    def with_keyframe(self, time: Fraction, value: int) -> "AnimatedValue":
        """Cria ou troca o keyframe em ``time`` (mantém a interpolação de um existente)."""
        current = self.keyframe_at(time)
        interpolation = current.interpolation if current else Interpolation.LINEAR
        others = [k for k in self.keyframes if k.time != time]
        keys = sorted([*others, Keyframe(time, value, interpolation)], key=lambda k: k.time)
        return AnimatedValue(self.base, tuple(keys))

    def without_keyframe(self, time: Fraction) -> "AnimatedValue":
        """Remove o keyframe em ``time``; sem nenhum, o valor fixo vira o do último."""
        removed = self.keyframe_at(time)
        if removed is None:
            return self
        keys = tuple(k for k in self.keyframes if k.time != time)
        return AnimatedValue(self.base if keys else removed.value, keys)

    def require_range(self, name: str, limits: tuple[int, int]) -> None:
        low, high = limits
        for value in (self.base, *(k.value for k in self.keyframes)):
            if not low <= value <= high:
                raise DomainValidationError(f"{name} fora do intervalo {low}–{high}: {value}")


@dataclass(frozen=True)
class Transition:
    """Na emenda entre um clipe e o seguinte (encostados), guardada no clipe da esquerda.

    Não sobrepõe os clipes: usa a sobra do arquivo além de cada borda.
    """

    kind: TransitionKind
    duration: int  # quadros
    direction: Direction = Direction.LEFT  # só nos tipos com ``directional``

    def __post_init__(self) -> None:
        if not isinstance(self.kind, TransitionKind):
            raise DomainValidationError(f"Transição inválida: {self.kind!r}")
        if not isinstance(self.direction, Direction):
            raise DomainValidationError(f"Direção inválida: {self.direction!r}")
        _require_int("duração da transição", self.duration)
        if self.duration < 1:
            raise DomainValidationError("A transição precisa de pelo menos um quadro")

    @property
    def after_left(self) -> int:
        """Quadros usados além do fim do clipe da esquerda."""
        return (self.duration + 1) // 2

    @property
    def before_right(self) -> int:
        """Quadros usados antes do início do clipe da direita."""
        return self.duration // 2


def validate_speed(value: Fraction | int) -> Fraction:
    speed = exact_seconds(value, "velocidade")
    if not MIN_SPEED <= speed <= MAX_SPEED:
        raise DomainValidationError(f"Velocidade fora de {MIN_SPEED}x–{MAX_SPEED}x: {speed}")
    return speed


def _require_int(name: str, value: int) -> None:
    if isinstance(value, bool) or not isinstance(value, int):
        raise DomainValidationError(f"{name} precisa ser inteiro: {value!r}")


DEFAULT_VOLUME = AnimatedValue(100)
NEUTRAL_COLOR = AnimatedValue(0)
FIT_ZOOM = AnimatedValue(100)
CENTER_FOCUS = AnimatedValue(500)


def cover_zoom(source_width: int, source_height: int, canvas_width: int, canvas_height: int) -> int:
    """Zoom (em %) para a imagem cobrir a tela inteira, sem bordas pretas.

    Recebe o tamanho **de exibição** da fonte (já girado). Arredonda para cima, limitado a
    ``ZOOM_RANGE``."""
    for value in (source_width, source_height, canvas_width, canvas_height):
        if value <= 0:
            raise DomainValidationError("tamanhos precisam ser positivos")
    fit = min(Fraction(canvas_width, source_width), Fraction(canvas_height, source_height))
    cover = max(Fraction(canvas_width, source_width), Fraction(canvas_height, source_height))
    return min(ZOOM_RANGE[1], ceil(100 * cover / fit))
