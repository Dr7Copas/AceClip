"""Estilo das legendas do projeto (um só por projeto, escolhido pelo usuário). O padrão é o
visual da Fase 4: Anton branca com contorno preto e a palavra falada em laranja dourado.

O projeto guarda os campos, não o nome de um modelo pronto: mudar um modelo pronto depois
não muda projetos antigos."""

import re
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from app.domain.errors import DomainValidationError

# Anton vem com o AceClip (OFL); as outras são fontes do Windows 10/11, usadas pelo nome
# (conferido: o libass do FFmpeg 9.1 acha todas pelo DirectWrite). Não são copiadas.
CAPTION_FONTS = ("Anton", "Impact", "Arial Black", "Segoe UI Black", "Bahnschrift")
DEFAULT_FONT = "Anton"
GOLD = "#F2A81D"
RED = "#FF3D3D"
SCALE_RANGE = (50, 200)  # % sobre ``size``
OFFSET_RANGE = (-50, 50)  # % da altura da tela sobre ``position`` (positivo desce)
SPACING_RANGE = (-10, 50)  # % da altura da letra, entre as letras
CAPTION_SPEED_RANGE = (25, 400)  # % do ritmo normal
PERCENT_RANGE = (0, 100)
_COLOR = re.compile(r"#[0-9A-F]{6}")


class CaptionSize(StrEnum):
    SMALL = "small"
    MEDIUM = "medium"
    LARGE = "large"


class CaptionPosition(StrEnum):
    BOTTOM = "bottom"
    MIDDLE = "middle"
    TOP = "top"


class CaptionBackground(StrEnum):
    OUTLINE = "outline"  # contorno preto em volta das letras
    BOX = "box"  # caixa escura atrás do texto
    NONE = "none"  # só uma sombra leve


class CaptionAnimation(StrEnum):
    """Movimento das legendas (formato v10; as contas estão em ``motion``)."""

    NONE = "none"
    WORD_BY_WORD = "word_by_word"
    BOUNCE = "bounce"
    BEAT = "beat"
    SHAKE = "shake"
    ZOOM = "zoom"
    TYPEWRITER = "typewriter"


@dataclass(frozen=True)
class CaptionStyle:
    font: str = DEFAULT_FONT
    size: CaptionSize = CaptionSize.MEDIUM
    position: CaptionPosition = CaptionPosition.BOTTOM
    text_color: str = "#FFFFFF"
    highlight: str | None = GOLD  # cor da palavra falada; None = sem destaque
    background: CaptionBackground = CaptionBackground.OUTLINE
    uppercase: bool = False
    # fonte do usuário (Etapa 6.6): ``font`` é a família lida do arquivo, que precisa existir
    # ao exportar; None = uma de ``CAPTION_FONTS``
    font_path: Path | None = None
    animation: CaptionAnimation = CaptionAnimation.NONE
    animation_speed: int = 100
    animation_intensity: int = 50
    scale: int = 100
    offset_y: int = 0
    spacing: int = 0
    glow: str | None = None  # brilho de neon em volta das letras; None = sem brilho
    shadow: int | None = None  # %; None = a sombra de cada ``background``, como até a v9
    emphasis: str = RED  # cor das palavras marcadas em ``Caption.emphasis``

    def __post_init__(self) -> None:
        if self.font_path is None:
            if self.font not in CAPTION_FONTS:
                raise DomainValidationError(f"Fonte de legenda desconhecida: {self.font!r}")
        elif (
            not isinstance(self.font_path, Path)
            or not isinstance(self.font, str)
            or not (self.font.strip())
        ):
            raise DomainValidationError("Fonte do usuário inválida")
        for name, kind in (
            ("size", CaptionSize),
            ("position", CaptionPosition),
            ("background", CaptionBackground),
            ("animation", CaptionAnimation),
        ):
            if not isinstance(getattr(self, name), kind):
                raise DomainValidationError(f"Valor inválido em {name}: {getattr(self, name)!r}")
        object.__setattr__(self, "text_color", _color(self.text_color))
        object.__setattr__(self, "emphasis", _color(self.emphasis))
        if self.highlight is not None:
            object.__setattr__(self, "highlight", _color(self.highlight))
        if not isinstance(self.uppercase, bool):
            raise DomainValidationError("uppercase precisa ser verdadeiro ou falso")
        if self.glow is not None:
            object.__setattr__(self, "glow", _color(self.glow))
        for name, (low, high) in (
            ("animation_speed", CAPTION_SPEED_RANGE),
            ("animation_intensity", PERCENT_RANGE),
            ("scale", SCALE_RANGE),
            ("offset_y", OFFSET_RANGE),
            ("spacing", SPACING_RANGE),
            ("shadow", PERCENT_RANGE),
        ):
            value = getattr(self, name)
            if name == "shadow" and value is None:
                continue
            if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
                raise DomainValidationError(f"Valor inválido em {name}: {value!r}")


def _color(value: object) -> str:
    if not isinstance(value, str) or not _COLOR.fullmatch(value.upper()):
        raise DomainValidationError(f"Cor inválida: {value!r} (use #RRGGBB)")
    return value.upper()


DEFAULT_CAPTION_STYLE = CaptionStyle()
