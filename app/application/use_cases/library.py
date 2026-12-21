"""Biblioteca de efeitos sonoros: os do AceClip e os do usuário. Nada é gerado, importado
ou posto na timeline sozinho: cada ação vem de um clique do usuário."""

import uuid
from pathlib import Path

from app.application.ports.library_store import LibraryStore
from app.domain.library import (
    AUDIO_EXTENSIONS,
    BUILTIN_SOUNDS,
    LibraryError,
    LibraryItem,
    LibraryKind,
    Origin,
)
from app.domain.preferences import path_key

NOT_AUDIO = "não é um arquivo de som aceito"
ALREADY = "já está na biblioteca"
GONE = "O arquivo não está mais em: {path}"


class LibraryUseCases:
    def __init__(self, store: LibraryStore | None, unavailable_reason: str | None = None):
        self._store = store
        self._reason = unavailable_reason or "Biblioteca indisponível."

    @property
    def available(self) -> bool:
        return self._store is not None

    @property
    def unavailable_reason(self) -> str | None:
        return None if self.available else self._reason

    def items(self) -> list[LibraryItem]:
        """Os efeitos do AceClip primeiro, depois os do usuário, na ordem em que entraram."""
        if self._store is None:
            return []
        builtin = [
            LibraryItem(s.item_id, LibraryKind.SOUND, s.name, self._store.builtin_path(s),
                        Origin.ACECLIP)
            for s in BUILTIN_SOUNDS
        ]  # fmt: skip
        return builtin + self._store.user_items()

    def missing(self, item: LibraryItem) -> bool:
        """Um som do usuário que saiu do lugar (os do AceClip são gerados ao usar)."""
        return item.origin is Origin.USER and not item.path.is_file()

    def add(self, paths: list[Path]) -> tuple[list[LibraryItem], list[str]]:
        """Guarda os caminhos dos sons escolhidos. Devolve (adicionados, recusados com o
        motivo). Levanta ``LibraryError`` se não der para gravar."""
        store = self._require()
        current = store.user_items()
        known = {path_key(i.path) for i in current}
        added, refused = [], []
        for path in paths:
            if path.suffix.lower() not in AUDIO_EXTENSIONS:
                refused.append(f"{path.name}: {NOT_AUDIO}")
            elif not path.is_file():
                refused.append(f"{path.name}: arquivo não encontrado")
            elif path_key(path) in known:
                refused.append(f"{path.name}: {ALREADY}")
            else:
                item = LibraryItem(
                    f"seu-{uuid.uuid4().hex[:12]}", LibraryKind.SOUND, path.stem, path, Origin.USER
                )
                added.append(item)
                known.add(path_key(path))
        if added:
            store.save_user_items(current + added)
        return added, refused

    def remove(self, item_id: str) -> bool:
        """Tira um som do usuário da lista; o arquivo dele não é apagado."""
        store = self._require()
        current = store.user_items()
        kept = [i for i in current if i.item_id != item_id]
        if len(kept) == len(current):
            return False
        store.save_user_items(kept)
        return True

    def file_for(self, item: LibraryItem) -> Path:
        """O arquivo para ouvir ou usar no projeto (gera o efeito do AceClip na primeira vez).
        Levanta ``LibraryError`` com mensagem pronta."""
        store = self._require()
        if item.origin is Origin.ACECLIP:
            sound = next((s for s in BUILTIN_SOUNDS if s.item_id == item.item_id), None)
            if sound is None:
                raise LibraryError("Efeito desconhecido.")
            return store.ensure_builtin(sound)
        if not item.path.is_file():
            raise LibraryError(GONE.format(path=item.path))
        return item.path

    def _require(self) -> LibraryStore:
        if self._store is None:
            raise LibraryError(self._reason)
        return self._store
