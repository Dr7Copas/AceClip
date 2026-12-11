"""Lista de projetos recentes (mais recente primeiro, sem duplicatas, com limite).

Puro: não verifica se os arquivos existem (um disco desconectado é um caso normal);
quem consulta decide como mostrar entradas ausentes.
"""

import ntpath
import unicodedata
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from app.domain.errors import DomainValidationError


def path_key(path: Path | str) -> str:
    """Chave de comparação de caminhos no Windows (ignora maiúsculas e separadores)."""
    return ntpath.normcase(ntpath.normpath(str(path)))


@dataclass(frozen=True)
class RecentProject:
    path: Path
    name: str
    last_used_at: datetime

    def __post_init__(self) -> None:
        if not isinstance(self.path, Path) or not self.path.is_absolute():
            raise DomainValidationError(
                f"Caminho de projeto recente precisa ser absoluto: {self.path}"
            )
        if not isinstance(self.name, str) or not self.name.strip():
            raise DomainValidationError("Nome de projeto recente não pode ficar vazio")
        object.__setattr__(self, "name", unicodedata.normalize("NFC", self.name).strip())
        when = self.last_used_at
        if not isinstance(when, datetime) or when.tzinfo is None or when.utcoffset() is None:
            raise DomainValidationError("Data de uso precisa ter fuso horário")

    @property
    def key(self) -> str:
        return path_key(self.path)


@dataclass(frozen=True)
class RecentProjects:
    entries: tuple[RecentProject, ...] = ()

    def __post_init__(self) -> None:
        entries = tuple(self.entries)
        keys = [entry.key for entry in entries]
        if len(keys) != len(set(keys)):
            raise DomainValidationError("Lista de projetos recentes com caminhos repetidos")
        object.__setattr__(self, "entries", entries)

    def __len__(self) -> int:
        return len(self.entries)

    def record(self, entry: RecentProject, limit: int) -> "RecentProjects":
        """Coloca ``entry`` no topo (substituindo o mesmo caminho) e aplica o limite."""
        others = tuple(e for e in self.entries if e.key != entry.key)
        return RecentProjects(((entry, *others))[:limit])

    def without(self, path: Path | str) -> "RecentProjects":
        key = path_key(path)
        return RecentProjects(tuple(e for e in self.entries if e.key != key))

    def truncated(self, limit: int) -> "RecentProjects":
        return RecentProjects(self.entries[:limit])
