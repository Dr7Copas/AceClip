"""Modelo de tempo do AceClip (sem ``float``).

- Posições e durações **na timeline**: inteiros em quadros do projeto.
- Pontos **dentro de um arquivo de mídia**: segundos exatos como ``Fraction``.

``float`` é recusado porque acumula erro (ex.: 29,97 fps em gravações longas).
"""

from enum import Enum
from fractions import Fraction
from math import ceil, floor

from app.domain.errors import DomainValidationError
from app.domain.project.frame_rate import FrameRate


class Rounding(Enum):
    FLOOR = "floor"  # só quadros completos (ex.: quantos cabem numa duração)
    NEAREST = "nearest"  # quadro mais próximo; meio quadro arredonda para cima
    CEIL = "ceil"


def exact_seconds(value: Fraction | int, field_name: str = "tempo") -> Fraction:
    """Converte para ``Fraction`` não negativa; recusa ``float``, ``bool`` e outros tipos."""
    if isinstance(value, bool) or not isinstance(value, Fraction | int):
        raise DomainValidationError(f"{field_name} precisa ser Fraction ou inteiro: {value!r}")
    seconds = Fraction(value)
    if seconds < 0:
        raise DomainValidationError(f"{field_name} não pode ser negativo: {seconds}")
    return seconds


def frames_to_seconds(frames: int, frame_rate: FrameRate) -> Fraction:
    """Instante exato em que começa o quadro ``frames``."""
    if isinstance(frames, bool) or not isinstance(frames, int) or frames < 0:
        raise DomainValidationError(f"Quantidade de quadros inválida: {frames!r}")
    return frames * frame_rate.frame_duration


def seconds_to_frames(
    seconds: Fraction | int, frame_rate: FrameRate, rounding: Rounding = Rounding.FLOOR
) -> int:
    frames = exact_seconds(seconds) * frame_rate.as_fraction()
    if rounding is Rounding.FLOOR:
        return floor(frames)
    if rounding is Rounding.CEIL:
        return ceil(frames)
    return floor(frames + Fraction(1, 2))
