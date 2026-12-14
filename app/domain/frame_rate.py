"""Taxa de quadros como fração exata (ex.: 30000/1001 para 29,97 fps).

Guardar como fração evita o desvio acumulado de ``float`` em timecodes longos.
"""

from dataclasses import dataclass
from fractions import Fraction
from typing import ClassVar

from app.domain.errors import DomainValidationError

MAX_FPS = 1000


@dataclass(frozen=True, slots=True)
class FrameRate:
    numerator: int
    denominator: int = 1

    NTSC_23_976: ClassVar["FrameRate"]
    FILM_24: ClassVar["FrameRate"]
    PAL_25: ClassVar["FrameRate"]
    NTSC_29_97: ClassVar["FrameRate"]
    FPS_30: ClassVar["FrameRate"]
    PAL_50: ClassVar["FrameRate"]
    NTSC_59_94: ClassVar["FrameRate"]
    FPS_60: ClassVar["FrameRate"]
    FPS_120: ClassVar["FrameRate"]
    FPS_144: ClassVar["FrameRate"]
    FPS_240: ClassVar["FrameRate"]

    def __post_init__(self) -> None:
        for field_name in ("numerator", "denominator"):
            value = getattr(self, field_name)
            if isinstance(value, bool) or not isinstance(value, int):
                raise DomainValidationError(
                    f"FrameRate.{field_name} precisa ser inteiro: {value!r}"
                )
        if self.numerator <= 0 or self.denominator <= 0:
            raise DomainValidationError(
                f"Taxa de quadros precisa ser positiva: {self.numerator}/{self.denominator}"
            )
        if self.as_fraction() > MAX_FPS:
            raise DomainValidationError(f"Taxa de quadros acima de {MAX_FPS} fps: {self}")
        # Normaliza (60/2 -> 30/1) para que taxas iguais sejam iguais.
        reduced = self.as_fraction()
        object.__setattr__(self, "numerator", reduced.numerator)
        object.__setattr__(self, "denominator", reduced.denominator)

    @classmethod
    def parse(cls, text: str) -> "FrameRate":
        """Aceita ``"30"``, ``"30000/1001"``. Decimais (``"29.97"``) são recusados de propósito:
        são ambíguos e não representam 30000/1001 exatamente."""
        parts = text.strip().split("/")
        if len(parts) > 2 or not all(part.strip().isdigit() for part in parts):
            raise DomainValidationError(
                f"Taxa de quadros inválida: {text!r} (use '30' ou '30000/1001')"
            )
        numbers = [int(part) for part in parts]
        return cls(*numbers)

    def as_fraction(self) -> Fraction:
        return Fraction(self.numerator, self.denominator)

    def as_float(self) -> float:
        return self.numerator / self.denominator

    @property
    def frame_duration(self) -> Fraction:
        """Duração exata de um quadro em segundos."""
        return Fraction(self.denominator, self.numerator)

    def __str__(self) -> str:
        if self.denominator == 1:
            return str(self.numerator)
        return f"{self.numerator}/{self.denominator}"


FrameRate.NTSC_23_976 = FrameRate(24000, 1001)
FrameRate.FILM_24 = FrameRate(24)
FrameRate.PAL_25 = FrameRate(25)
FrameRate.NTSC_29_97 = FrameRate(30000, 1001)
FrameRate.FPS_30 = FrameRate(30)
FrameRate.PAL_50 = FrameRate(50)
FrameRate.NTSC_59_94 = FrameRate(60000, 1001)
FrameRate.FPS_60 = FrameRate(60)
FrameRate.FPS_120 = FrameRate(120)
FrameRate.FPS_144 = FrameRate(144)
FrameRate.FPS_240 = FrameRate(240)
