"""Estado de um projeto aberto no app: o projeto, onde está salvo e o que falta salvar."""

from dataclasses import dataclass
from pathlib import Path

from app.domain.project import AceClipProject, ProjectState


@dataclass
class ProjectDocument:
    project: AceClipProject
    path: Path | None = None
    # Conteúdo do projeto no último salvamento/abertura; None = nunca salvo.
    saved_state: ProjectState | None = None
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
        # Compara conteúdo, não datas: desfazer até o que foi salvo volta a contar como salvo.
        return self.saved_state is None or self.project.state() != self.saved_state

    def mark_saved(self, state: ProjectState | None = None) -> None:
        """``state``: o conteúdo que foi gravado (no salvamento em background, o usuário pode
        ter mexido depois; aí o documento continua com alterações)."""
        self.saved_state = self.project.state() if state is None else state
