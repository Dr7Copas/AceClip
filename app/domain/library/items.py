"""Itens da biblioteca: efeitos do AceClip (gerados por ele), recursos de terceiros que vêm
junto (com autor e licença) e os do usuário (os arquivos ficam onde estão; a biblioteca só
guarda o caminho)."""

import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

AUDIO_EXTENSIONS = frozenset({".wav", ".mp3", ".ogg", ".flac", ".m4a", ".aac", ".opus"})
VIDEO_EXTENSIONS = frozenset({".mp4", ".mov", ".webm", ".mkv", ".avi", ".m4v"})
FONT_EXTENSIONS = frozenset({".ttf", ".otf"})


class LibraryError(Exception):
    """Operação da biblioteca recusada (mensagem pronta para o usuário)."""


class LibraryKind(StrEnum):
    SOUND = "som"  # efeitos sonoros (6.3)
    IMAGE = "imagem"  # para pôr por cima do vídeo (6.6)
    VIDEO = "video"  # animações e efeitos para pôr por cima do vídeo (9.13)
    FONT = "fonte"  # para legendas e textos por cima (6.6); o nome é a família do arquivo


class Origin(StrEnum):
    ACECLIP = "aceclip"  # gerado pelo AceClip: sem licença de terceiros
    PACK = "pacote"  # vem com o AceClip, de terceiros: autor e licença no manifesto
    USER = "seu"  # arquivo do usuário, no lugar onde está


@dataclass(frozen=True)
class AssetFacts:
    """O que se sabe do arquivo; 0 e ``False`` também valem por "não foi lido"."""

    duration: float = 0.0  # segundos (sons e vídeos)
    width: int = 0
    height: int = 0
    has_alpha: bool = False  # tem canal de transparência (pode estar todo opaco)


NO_FACTS = AssetFacts()


@dataclass(frozen=True)
class AssetDetails:
    """O que o usuário informa sobre os arquivos dele."""

    category: str = ""
    author: str = ""
    license: str = ""
    source_url: str = ""
    attribution_required: bool = False


@dataclass(frozen=True)
class LibraryItem:
    item_id: str
    kind: LibraryKind
    name: str
    path: Path
    origin: Origin
    category: str = ""
    author: str = ""
    license: str = ""  # ex.: "CC0-1.0"
    source_url: str = ""
    attribution_required: bool = False
    keywords: tuple[str, ...] = ()
    sync_seconds: float = 0.0  # ponto forte do som (0 = começo, ou não informado)
    sample: Path | None = None  # imagem que mostra o vídeo na lista
    facts: AssetFacts = NO_FACTS

    @property
    def removable(self) -> bool:
        """Só os do usuário saem da lista (o arquivo dele nunca é apagado)."""
        return self.origin is Origin.USER

    def matches(self, query: str) -> bool:
        """Todas as palavras de ``query`` aparecem no item, sem diferenciar acentos."""
        words = [self.name, self.category, self.author, self.license, *self.keywords]
        if self.facts.has_alpha:
            words.append("transparente")
        text = _plain(" ".join(words))
        return all(word in text for word in _plain(query).split())


def _plain(text: str) -> str:
    split = unicodedata.normalize("NFD", text.casefold())
    return "".join(c for c in split if unicodedata.category(c) != "Mn")


def filter_items(
    items: Iterable[LibraryItem],
    query: str = "",
    category: str | None = None,
    favorites: frozenset[str] | None = None,
) -> list[LibraryItem]:
    """``favorites``: só os desses identificadores (``None`` = todos)."""
    return [
        item
        for item in items
        if (category is None or item.category == category)
        and (favorites is None or item.item_id in favorites)
        and item.matches(query)
    ]
