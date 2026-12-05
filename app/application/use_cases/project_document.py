"""Estado de um projeto aberto no app: o projeto, onde está salvo e o que falta salvar."""

from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from app.domain.project import AceClipProject


@dataclass
class ProjectDocument:
    project: AceClipProject
    path: Path | None = None
    # Data de modificação do projeto no último salvamento/abertura; None = nunca salvo.
    saved_modified_at: datetime | None = None
    # Versão antiga do formato cujo arquivo precisa de backup antes de ser sobrescrito.
    pending_backup_version: int | None = None

    @property
    def display_name(self) -> str:
        return self.project.name

    @property
    def is_saved_to_disk(self) -> bool:
        return self.path is not None

    @property
    def has_unsaved_changes(self) -> bool:
        return self.saved_modified_at is None or self.project.modified_at != self.saved_modified_at
