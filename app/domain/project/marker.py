"""Marcadores da timeline (ex.: um momento importante da gravação)."""

import re
import unicodedata
import uuid
from dataclasses import dataclass

from app.domain.errors import DomainValidationError

MAX_LABEL_LENGTH = 60
DEFAULT_COLOR = "#f2a81d"
_COLOR = re.compile(r"#[0-9a-f]{6}")


@dataclass(frozen=True)
class Marker:
    marker_id: str
    frame: int
    label: str
    color: str = DEFAULT_COLOR

    def __post_init__(self) -> None:
        try:
            object.__setattr__(self, "marker_id", str(uuid.UUID(self.marker_id)))
        except (AttributeError, TypeError, ValueError) as error:
            raise DomainValidationError(f"Marcador sem UUID válido: {self.marker_id!r}") from error
        if isinstance(self.frame, bool) or not isinstance(self.frame, int) or self.frame < 0:
            raise DomainValidationError(f"Posição de marcador inválida: {self.frame!r}")
        if not isinstance(self.label, str):
            raise DomainValidationError("Nome do marcador precisa ser texto")
        label = unicodedata.normalize("NFC", self.label).strip()
        if len(label) > MAX_LABEL_LENGTH:
            raise DomainValidationError(f"Nome do marcador passa de {MAX_LABEL_LENGTH} caracteres")
        if any(unicodedata.category(char) == "Cc" for char in label):
            raise DomainValidationError("Nome do marcador contém caracteres de controle")
        object.__setattr__(self, "label", label)  # pode ficar vazio
        if not isinstance(self.color, str) or not _COLOR.fullmatch(self.color.lower()):
            raise DomainValidationError(f"Cor de marcador inválida (use #rrggbb): {self.color!r}")
        object.__setattr__(self, "color", self.color.lower())


def new_marker_id() -> str:
    return str(uuid.uuid4())


def sorted_markers(markers: tuple[Marker, ...]) -> tuple[Marker, ...]:
    if len({marker.marker_id for marker in markers}) != len(markers):
        raise DomainValidationError("Marcadores repetidos")
    return tuple(sorted(markers, key=lambda marker: (marker.frame, marker.marker_id)))
