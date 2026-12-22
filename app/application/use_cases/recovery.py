"""Recuperação depois de uma queda (Etapa 7.4), sem Qt.

Enquanto o projeto aberto tem alterações não salvas, a interface pede ``snapshot`` a cada
minuto e grava em background; sem nada por salvar (salvou, desfez até o salvo, fechou,
descartou), a cópia sai. Ao abrir, as cópias de AceClips que caíram são oferecidas:
recuperar é escolha do usuário.
"""

import logging

from app.application.ports import UserPrompts
from app.application.ports.recovery_store import RecoveryStore
from app.application.use_cases.project_document import ProjectDocument
from app.application.use_cases.workspace import Workspace
from app.domain.project import ProjectState
from app.domain.recovery import RecoveryEntry, RecoveryError, RecoverySnapshot

AUTOSAVE_INTERVAL_SECONDS = 60

_logger = logging.getLogger(__name__)


class AutoRecovery:
    def __init__(self, workspace: Workspace, store: RecoveryStore, prompts: UserPrompts) -> None:
        self._workspace = workspace
        self._store = store
        self._prompts = prompts
        self._written: ProjectState | None = None
        self._has_copy = False
        workspace.subscribe(self._changed)

    def _changed(self, document: ProjectDocument | None) -> None:
        if document is None or not document.has_unsaved_changes:
            if self._has_copy:
                self._store.discard()
            self._has_copy, self._written = False, None

    def snapshot(self) -> RecoverySnapshot | None:
        """Na thread da interface: só quando algo mudou desde a última cópia."""
        document = self._workspace.document
        if document is None or not document.has_unsaved_changes:
            return None
        state = document.project.state()
        if state == self._written:
            return None
        copy = self._store.snapshot(
            document.project, document.path, document.pending_backup_version
        )
        self._written, self._has_copy = state, True
        return copy

    def write(self, snapshot: RecoverySnapshot) -> bool:
        """Em background."""
        return self._store.write(snapshot)

    def write_failed(self) -> None:
        """A gravação falhou: a próxima vez tenta de novo, mesmo sem nova alteração (a cópia
        antiga, se houver, continua sendo apagada quando não houver nada por salvar)."""
        self._written = None

    def finish(self) -> None:
        """Saída normal (o usuário já decidiu sobre o que não estava salvo)."""
        self._store.discard()
        self._has_copy, self._written = False, None

    def leftovers(self) -> list[RecoveryEntry]:
        """Pode ler disco: chamar em background."""
        return self._store.leftovers()

    def recover(self, entry: RecoveryEntry) -> bool:
        try:
            loaded = self._store.load(entry)
        except RecoveryError as error:
            self._prompts.show_error("Recuperar projeto", str(error))
            return False
        pending = entry.pending_backup_version
        if pending is None and loaded.migrated and entry.original_saved_at is not None:
            # cópia de um AceClip anterior: salvar agora troca o formato do arquivo do usuário
            pending = loaded.source_version
        if not self._workspace.restore(loaded.project, entry.original, pending):
            return False
        # a cópia nova (desta sessão) existe antes de a antiga sair
        copy = self.snapshot()
        try:
            if copy is not None:
                self._store.write(copy)
        except OSError as error:
            _logger.warning("Cópia de recuperação não gravada: %s", error)
            return True  # a antiga fica: ainda serve se o app cair de novo
        self._store.remove(entry)
        return True

    def drop(self, entry: RecoveryEntry) -> None:
        self._store.remove(entry)
