"""Uma sobreposição fica por cima do vídeo nos quadros [start, end) da timeline, num dos 9
pontos da tela (com margem), e não acompanha os clipes quando eles mudam de lugar.

Imagem: arquivo do usuário, referenciado onde está; a altura é ``size`` % do lado menor da
tela. Texto: ``size`` % do lado menor é a altura da letra; fonte pelo nome (do AceClip ou
do Windows) ou um arquivo de fonte do usuário (``font_path``).

Vídeo (formato v10): uma mídia do projeto, sem som, a partir de ``source_in``. Com ``loop``,
depois do fim o arquivo recomeça do zero, até ``end``; sem, a sobreposição some quando ele
acaba. ``fill`` cobre a tela inteira."""

import re
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from fractions import Fraction
from pathlib import Path

from app.domain.errors import DomainValidationError
from app.domain.media import MediaSource
from app.domain.timing import exact_seconds

IMAGE_EXTENSIONS = frozenset({".png", ".jpg", ".jpeg", ".webp"})
MAX_OVERLAY_TEXT = 200
_COLOR = re.compile(r"#[0-9A-F]{6}")


class OverlayKind(StrEnum):
    IMAGE = "image"
    TEXT = "text"
    VIDEO = "video"


class OverlayBlend(StrEnum):
    NORMAL = "normal"  # por cima (respeita a transparência do arquivo)
    SCREEN = "screen"  # soma a luz: o fundo preto some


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
    # só vídeo
    media_id: str | None = None
    source_in: Fraction = Fraction(0)  # segundos do arquivo
    loop: bool = False
    blend: OverlayBlend = OverlayBlend.NORMAL
    fill: bool = False  # cobre a tela, sem ``position`` nem ``size``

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
        self._check_video()
        if self.kind is OverlayKind.IMAGE:
            if (
                not isinstance(self.image, Path)
                or self.image.suffix.lower() not in IMAGE_EXTENSIONS
            ):
                raise DomainValidationError("Imagem de sobreposição: use PNG, JPG ou WebP")
        elif self.kind is OverlayKind.TEXT:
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

    def _check_video(self) -> None:
        if not isinstance(self.blend, OverlayBlend) or not (
            isinstance(self.loop, bool) and isinstance(self.fill, bool)
        ):
            raise DomainValidationError("Opções de vídeo por cima inválidas")
        object.__setattr__(self, "source_in", exact_seconds(self.source_in, "source_in"))
        if self.kind is OverlayKind.VIDEO:
            try:
                object.__setattr__(self, "media_id", str(uuid.UUID(self.media_id)))
            except (ValueError, TypeError, AttributeError) as error:
                raise DomainValidationError("Vídeo por cima sem a mídia") from error
        elif (self.media_id, self.source_in, self.loop, self.blend, self.fill) != (
            None, Fraction(0), False, OverlayBlend.NORMAL, False,
        ):  # fmt: skip
            raise DomainValidationError("Mídia, repetição e mistura são de vídeo por cima")

    def require_inside(self, source: MediaSource) -> None:
        """O vídeo por cima precisa ter imagem a partir de ``source_in``."""
        if source.info.video is None:
            raise DomainValidationError(f"{source.display_name} não tem imagem")
        if source.info.is_photo:
            raise DomainValidationError(
                f"{source.display_name} é uma foto: use Imagem… nas Sobreposições"
            )
        if self.source_in >= source.info.duration:
            raise DomainValidationError(f"O vídeo por cima passa do fim de {source.display_name}")

    @property
    def name(self) -> str:
        if self.kind is OverlayKind.VIDEO:
            return "vídeo"  # o nome do arquivo está na mídia do projeto
        if self.kind is OverlayKind.IMAGE and self.image is not None:
            return self.image.name
        return self.text.replace("\n", " ")


def checked_overlays(
    overlays: tuple[Overlay, ...], media: Mapping[str, MediaSource]
) -> tuple[Overlay, ...]:
    """A ordem é a de empilhamento: a última fica por cima das outras."""
    if not all(isinstance(o, Overlay) for o in overlays):
        raise DomainValidationError("Sobreposição inválida")
    if len({o.overlay_id for o in overlays}) != len(overlays):
        raise DomainValidationError("Sobreposições repetidas")
    for overlay in overlays:
        if overlay.kind is not OverlayKind.VIDEO:
            continue
        source = media.get(overlay.media_id)
        if source is None:
            raise DomainValidationError("Vídeo por cima de uma mídia que não está no projeto")
        overlay.require_inside(source)
    return tuple(overlays)
