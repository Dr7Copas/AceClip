"""Itens da biblioteca: efeitos do AceClip (gerados por ele) e os do usuário (os arquivos
ficam onde estão; a biblioteca só guarda o caminho)."""

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

AUDIO_EXTENSIONS = frozenset({".wav", ".mp3", ".ogg", ".flac", ".m4a", ".aac", ".opus"})
FONT_EXTENSIONS = frozenset({".ttf", ".otf"})


class LibraryError(Exception):
    """Operação da biblioteca recusada (mensagem pronta para o usuário)."""


class LibraryKind(StrEnum):
    SOUND = "som"  # efeitos sonoros (6.3)
    IMAGE = "imagem"  # para pôr por cima do vídeo (6.6)
    FONT = "fonte"  # para legendas e textos por cima (6.6); o nome é a família do arquivo


class Origin(StrEnum):
    ACECLIP = "aceclip"  # gerado pelo AceClip: sem licença de terceiros
    USER = "seu"  # arquivo do usuário, no lugar onde está


@dataclass(frozen=True)
class LibraryItem:
    item_id: str
    kind: LibraryKind
    name: str
    path: Path
    origin: Origin

    @property
    def removable(self) -> bool:
        """Só os do usuário saem da lista (o arquivo dele nunca é apagado)."""
        return self.origin is Origin.USER
