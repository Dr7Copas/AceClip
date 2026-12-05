"""Resolução do quadro do projeto (canvas)."""

from dataclasses import dataclass
from fractions import Fraction
from typing import ClassVar

from app.domain.errors import DomainValidationError

MIN_DIMENSION = 16
MAX_DIMENSION = 16384  # 16K; acima disso nenhum encoder alvo suporta


@dataclass(frozen=True, slots=True)
class Resolution:
    """Largura e altura em pixels.

    Dimensões precisam ser pares: H.264/HEVC em yuv420 (formato de exportação padrão)
    não aceitam dimensões ímpares.
    """

    width: int
    height: int

    HD_720: ClassVar["Resolution"]
    FULL_HD: ClassVar["Resolution"]
    QHD: ClassVar["Resolution"]
    UHD_4K: ClassVar["Resolution"]
    VERTICAL_FULL_HD: ClassVar["Resolution"]
    SQUARE_1080: ClassVar["Resolution"]

    def __post_init__(self) -> None:
        for field_name in ("width", "height"):
            value = getattr(self, field_name)
            if isinstance(value, bool) or not isinstance(value, int):
                raise DomainValidationError(
                    f"Resolution.{field_name} precisa ser inteiro: {value!r}"
                )
            if not MIN_DIMENSION <= value <= MAX_DIMENSION:
                raise DomainValidationError(
                    f"{field_name} fora do intervalo {MIN_DIMENSION}–{MAX_DIMENSION}: {value}"
                )
            if value % 2:
                raise DomainValidationError(f"{field_name} precisa ser par: {value}")

    @property
    def aspect_ratio(self) -> Fraction:
        return Fraction(self.width, self.height)

    @property
    def is_vertical(self) -> bool:
        return self.height > self.width

    def __str__(self) -> str:
        return f"{self.width}x{self.height}"


Resolution.HD_720 = Resolution(1280, 720)
Resolution.FULL_HD = Resolution(1920, 1080)
Resolution.QHD = Resolution(2560, 1440)
Resolution.UHD_4K = Resolution(3840, 2160)
Resolution.VERTICAL_FULL_HD = Resolution(1080, 1920)
Resolution.SQUARE_1080 = Resolution(1080, 1080)
