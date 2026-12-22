"""Cópias de recuperação de projetos com alterações não salvas (Etapa 7.4)."""

from pathlib import Path
from typing import Protocol

from app.application.ports.project_store import LoadedProjectFile
from app.domain.project import AceClipProject
from app.domain.recovery import RecoveryEntry, RecoverySnapshot


class RecoveryStore(Protocol):
    def snapshot(
        self, project: AceClipProject, original: Path | None, pending_backup_version: int | None
    ) -> RecoverySnapshot:
        """Na thread da interface (rápido: ~0,1 s num projeto grande)."""
        ...

    def write(self, snapshot: RecoverySnapshot) -> bool:
        """Em background; False se a cópia foi descartada antes. Levanta ``OSError``."""
        ...

    def discard(self) -> None: ...

    def leftovers(self) -> list[RecoveryEntry]: ...

    def load(self, entry: RecoveryEntry) -> LoadedProjectFile:
        """Levanta ``RecoveryError``."""
        ...

    def remove(self, entry: RecoveryEntry) -> None: ...
