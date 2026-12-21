"""Uma sobreposição fica por cima do vídeo nos quadros [start, end) da timeline, num dos 9
pontos da tela (com margem), e não acompanha os clipes quando eles mudam de lugar.

Imagem: arquivo do usuário, referenciado onde está; a altura é ``size`` % do lado menor da
tela. Texto: ``size`` % do lado menor é a altura da letra; fonte pelo nome (do AceClip ou
do Windows) ou um arquivo de fonte do usuário (``font_path``)."""

import re
import uuid
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from app.domain.errors import DomainValidationError

IMAGE_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".webp"})
MAX_OVERLAY_TEXT = 200
_COLOR = re.compile(r"#[0-9A-F]{6}")


class OverlayKind(StrEnum):
    IMAGE = "image"
    TEXT = "text"


class OverlayPosition(StrEnum):
    TOP_LEFT = "top_left"
    TOP = "top"
    TOP_RIGHT = "top_right"
    LEFT = "left"
    CENTER = "center"
    RIGHT = "right"
    BOTTOM_LEFT = "bottom_left"
    BOTTOM = "bottom"
    BOTTOM_RIGHT = "bottom_right"

    @property
    def column(self) -> int:
        """0 esquerda, 1 centro, 2 direita."""
        return list(OverlayPosition).index(self) % 3

    @property
    def row(self) -> int:
        """0 em cima, 1 meio, 2 embaixo."""
        return list(OverlayPosition).index(self) // 3


def new_overlay_id() -> str:
    return str(uuid.uuid4())


@dataclass(frozen=True)
class Overlay:
    overlay_id: str
    kind: OverlayKind
    start: int  # quadros da timeline
    end: int
    position: OverlayPosition = OverlayPosition.TOP_RIGHT
    size: int = 15  # % do lado menor da tela
    opacity: int = 100  # %
    image: Path | None = None
    text: str = ""
    font: str = "Anton"
    font_path: Path | None = None  # fonte do usuário (o arquivo precisa existir ao exportar)
    color: str = "#FFFFFF"

    def __post_init__(self) -> None:
        try:
            object.__setattr__(self, "overlay_id", str(uuid.UUID(self.overlay_id)))
        except (ValueError, TypeError, AttributeError) as error:
            raise DomainValidationError(f"overlay_id não é um UUID: {self.overlay_id!r}") from error
        if not isinstance(self.kind, OverlayKind) or not isinstance(self.position, OverlayPosition):
            raise DomainValidationError("Tipo ou posição de sobreposição inválidos")
        for name, low, high in (("start", 0, None), ("size", 1, 100), ("opacity", 0, 100)):
            value = getattr(self, name)
            if (
                isinstance(value, bool)
                or not isinstance(value, int)
                or value < low
                or (high is not None and value > high)
            ):
                raise DomainValidationError(f"Valor inválido em {name}: {value!r}")
        if isinstance(self.end, bool) or not isinstance(self.end, int) or self.end <= self.start:
            raise DomainValidationError("A sobreposição precisa durar pelo menos um quadro")
        if self.kind is OverlayKind.IMAGE:
            if (
                not isinstance(self.image, Path)
                or self.image.suffix.lower() not in IMAGE_EXTENSIONS
            ):
                raise DomainValidationError("Imagem de sobreposição: use PNG, JPG ou WebP")
        else:
            text = self.text.strip() if isinstance(self.text, str) else ""
            if not text:
                raise DomainValidationError("O texto da sobreposição está vazio")
            if len(text) > MAX_OVERLAY_TEXT:
                raise DomainValidationError(f"Texto longo demais (até {MAX_OVERLAY_TEXT} letras)")
            object.__setattr__(self, "text", text)
            if not isinstance(self.font, str) or not self.font.strip():
                raise DomainValidationError("Fonte da sobreposição vazia")
            if self.font_path is not None and not isinstance(self.font_path, Path):
                raise DomainValidationError("Caminho de fonte inválido")
            if not isinstance(self.color, str) or not _COLOR.fullmatch(self.color.upper()):
                raise DomainValidationError(f"Cor inválida: {self.color!r} (use #RRGGBB)")
            object.__setattr__(self, "color", self.color.upper())

    @property
    def name(self) -> str:
        if self.kind is OverlayKind.IMAGE and self.image is not None:
            return self.image.name
        return self.text.replace("\n", " ")


def checked_overlays(overlays: tuple[Overlay, ...]) -> tuple[Overlay, ...]:
    """A ordem é a de empilhamento: a última fica por cima das outras."""
    if not all(isinstance(o, Overlay) for o in overlays):
        raise DomainValidationError("Sobreposição inválida")
    if len({o.overlay_id for o in overlays}) != len(overlays):
        raise DomainValidationError("Sobreposições repetidas")
    return tuple(overlays)
