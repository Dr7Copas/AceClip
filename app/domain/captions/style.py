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
        ):
            if not isinstance(getattr(self, name), kind):
                raise DomainValidationError(f"Valor inválido em {name}: {getattr(self, name)!r}")
        object.__setattr__(self, "text_color", _color(self.text_color))
        if self.highlight is not None:
            object.__setattr__(self, "highlight", _color(self.highlight))
        if not isinstance(self.uppercase, bool):
            raise DomainValidationError("uppercase precisa ser verdadeiro ou falso")


def _color(value: object) -> str:
    if not isinstance(value, str) or not _COLOR.fullmatch(value.upper()):
        raise DomainValidationError(f"Cor inválida: {value!r} (use #RRGGBB)")
    return value.upper()


DEFAULT_CAPTION_STYLE = CaptionStyle()
