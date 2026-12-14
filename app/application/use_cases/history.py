"""Desfazer e refazer: guarda o estado do projeto antes de cada ação do usuário.

Como mídia e timeline são imutáveis, cada entrada custa pouco (só referências).
"""

from dataclasses import dataclass

from app.domain.project.state import ProjectState

MAX_ENTRIES = 200


@dataclass(frozen=True)
class HistoryEntry:
    label: str  # ex.: "dividir clipe"
    state: ProjectState  # como o projeto estava antes (ou depois, na pilha de refazer)


class History:
    def __init__(self, limit: int = MAX_ENTRIES) -> None:
        self._limit = limit
        self._undo: list[HistoryEntry] = []
        self._redo: list[HistoryEntry] = []

    @property
    def undo_label(self) -> str | None:
        return self._undo[-1].label if self._undo else None

    @property
    def redo_label(self) -> str | None:
        return self._redo[-1].label if self._redo else None

    def record(self, label: str, before: ProjectState) -> None:
        """Uma ação nova descarta o que havia para refazer."""
        self._undo.append(HistoryEntry(label, before))
        del self._undo[: -self._limit]
        self._redo.clear()

    def undo(self, current: ProjectState) -> ProjectState | None:
        if not self._undo:
            return None
        entry = self._undo.pop()
        self._redo.append(HistoryEntry(entry.label, current))
        return entry.state

    def redo(self, current: ProjectState) -> ProjectState | None:
        if not self._redo:
            return None
        entry = self._redo.pop()
        self._undo.append(HistoryEntry(entry.label, current))
        return entry.state

    def clear(self) -> None:
        self._undo.clear()
        self._redo.clear()
