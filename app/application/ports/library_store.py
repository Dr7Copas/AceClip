"""Porta da biblioteca (implementada por ``JsonLibraryStore``)."""

from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from app.domain.library import BuiltinSound, LibraryItem
from app.domain.media import MediaSource


class LibraryStore(Protocol):
    def user_items(self) -> list[LibraryItem]:
        """Itens do usuário guardados (um índice ilegível vira lista vazia, com aviso no log)."""
        ...

    def save_user_items(self, items: list[LibraryItem]) -> None:
        """Levanta ``LibraryError`` se não der para gravar."""
        ...

    def favorites(self) -> frozenset[str]:
        """Identificadores marcados como favoritos."""
        ...

    def save_favorites(self, favorites: frozenset[str]) -> None:
        """Levanta ``LibraryError`` se não der para gravar."""
        ...

    def builtin_path(self, sound: BuiltinSound) -> Path:
        """Onde o efeito gerado fica (pode ainda não existir)."""
        ...

    def ensure_builtin(self, sound: BuiltinSound) -> Path:
        """Gera o arquivo do efeito, se ainda não existir. Levanta ``LibraryError``."""
        ...

    def pack_path(self, item: LibraryItem) -> Path:
        """Onde a cópia de um recurso do pacote fica (pode ainda não existir)."""
        ...

    def pack_copy(self, item: LibraryItem) -> Path:
        """Cópia de um recurso que vem com o AceClip, num lugar que não muda quando o
        programa é atualizado. Levanta ``LibraryError``."""
        ...


class AssetProber(Protocol):
    def probe_asset(
        self, path: Path, check_cancelled: Callable[[], None] | None = None
    ) -> tuple[MediaSource, bool]:
        """Como ``MediaProber.probe``, e se há canal de transparência, numa leitura só."""
        ...


class AssetPacks(Protocol):
    def items(self) -> list[LibraryItem]:
        """Recursos de terceiros que vêm com o AceClip (vazio se faltarem na instalação)."""
        ...
