"""Casos de uso de projeto: criar, abrir, salvar e salvar como.

Tudo que a interface precisa mostrar ao usuário em caso de falha chega como
``ProjectOperationError`` (mensagem pronta + caminho), sem expor tipos de infraestrutura.
"""

import logging
import os
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from app.application.ports import LoadedProjectFile, ProjectStore
from app.application.use_cases.project_document import ProjectDocument
from app.domain.errors import DomainValidationError
from app.domain.preferences import AppSettings, path_key
from app.domain.project import (
    DEFAULT_PROJECT_NAME,
    AceClipProject,
    FrameRate,
    ProjectState,
    Resolution,
)
from app.domain.project.project import utc_now

# Exceção documentada em ARCHITECTURE.md: a aplicação conhece os erros de armazenamento
# para traduzi-los; implementações continuam injetadas via ProjectStore.
from app.infrastructure.project_files.errors import ProjectStorageError

PROJECT_EXTENSION = ".aceclip"


@dataclass(frozen=True)
class PendingSave:
    """Um salvamento entre a thread da interface (bytes) e o disco (background)."""

    data: bytes
    state: ProjectState  # o conteúdo gravado (marca como salvo só ele)
    target: Path
    backup_version: int | None  # formato antigo sendo sobrescrito: backup antes
    overwriting: bool


_logger = logging.getLogger(__name__)


class ProjectOperationError(Exception):
    """Falha numa operação de projeto, com mensagem para o usuário."""

    def __init__(self, message: str, path: Path | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.path = path


@dataclass(frozen=True)
class SaveResult:
    path: Path
    backup_path: Path | None = None


ProjectUsedCallback = Callable[[Path, str], None]


class ProjectUseCases:
    def __init__(
        self,
        store: ProjectStore,
        clock: Callable[[], datetime] = utc_now,
        *,
        settings: Callable[[], AppSettings] = AppSettings,
        on_project_used: ProjectUsedCallback | None = None,
    ) -> None:
        """``settings`` fornece os padrões de novos projetos; ``on_project_used`` é chamado
        após abrir ou salvar com sucesso (ex.: registrar em projetos recentes)."""
        self._store = store
        self._clock = clock
        self._settings = settings
        self._on_project_used = on_project_used

    def create(
        self,
        name: str = DEFAULT_PROJECT_NAME,
        frame_rate: FrameRate | None = None,
        resolution: Resolution | None = None,
    ) -> ProjectDocument:
        """Sem ``frame_rate``/``resolution``, usa os padrões das configurações."""
        if frame_rate is None or resolution is None:
            defaults = self._settings()
            frame_rate = frame_rate or defaults.new_project_frame_rate
            resolution = resolution or defaults.new_project_resolution
        try:
            project = AceClipProject.create(name, frame_rate, resolution, clock=self._clock)
        except DomainValidationError as error:
            raise ProjectOperationError(str(error)) from error
        _logger.info("Projeto %s criado (%s, %s fps)", project.project_id, resolution, frame_rate)
        return ProjectDocument(project)

    def open(self, path: Path) -> ProjectDocument:
        return self.adopt(*self.load(path))

    def load(self, path: Path) -> tuple[Path, LoadedProjectFile]:
        """Lê o arquivo (pode demorar num disco de rede): pode rodar em background."""
        path = normalize_path(path)
        try:
            return path, self._store.open(path)
        except ProjectStorageError as error:
            raise ProjectOperationError(str(error), error.path or path) from error

    def adopt(self, path: Path, loaded: LoadedProjectFile) -> ProjectDocument:
        """Na thread da interface: o projeto lido vira o documento aberto."""
        document = ProjectDocument(
            project=loaded.project,
            path=path,
            saved_state=loaded.project.state(),
            pending_backup_version=loaded.source_version if loaded.migrated else None,
        )
        _logger.info("Projeto aberto: %s", path)
        self._notify_used(path, loaded.project.name)
        return document

    def save(self, document: ProjectDocument) -> SaveResult:
        if document.path is None:
            raise ProjectOperationError("Escolha onde salvar o projeto (Salvar como).")
        return self._write(document, document.path)

    def save_as(self, document: ProjectDocument, path: Path) -> SaveResult:
        return self._write(document, with_project_extension(normalize_path(path)))

    def _write(self, document: ProjectDocument, target: Path) -> SaveResult:
        pending = self.prepare_save(document, target)
        return self.finish_save(document, pending, self.write_save(pending))

    def prepare_save(self, document: ProjectDocument, target: Path) -> PendingSave:
        """Na thread da interface: gera os bytes (~0,1 s num projeto grande) e guarda o
        conteúdo que eles representam."""
        target = with_project_extension(normalize_path(target))
        overwriting = document.path is not None and same_file(document.path, target)
        try:
            data = self._store.encode(document.project, target)
        except ProjectStorageError as error:
            raise ProjectOperationError(str(error), error.path or target) from error
        backup = document.pending_backup_version if overwriting else None
        return PendingSave(data, document.project.state(), target, backup, overwriting)

    def write_save(self, pending: PendingSave) -> Path | None:
        """Disco (background): backup do formato antigo, se pendente, e o arquivo."""
        backup_path = None
        try:
            if pending.backup_version is not None:
                # Versões antigas do AceClip não abrem o arquivo regravado no formato atual.
                backup_path = self._store.backup(pending.target, pending.backup_version)
            self._store.write(pending.data, pending.target)
        except ProjectStorageError as error:
            raise ProjectOperationError(str(error), error.path or pending.target) from error
        _logger.info("Projeto salvo em %s", pending.target)
        return backup_path

    def finish_save(
        self, document: ProjectDocument, pending: PendingSave, backup_path: Path | None
    ) -> SaveResult:
        """Na thread da interface, depois de ``write_save`` dar certo."""
        if document.pending_backup_version is not None and (
            backup_path is not None or not pending.overwriting
        ):
            # Backup feito, ou salvo em outro lugar (original intacto): nada mais pendente.
            document.pending_backup_version = None
        document.path = pending.target
        document.mark_saved(pending.state)
        self._notify_used(pending.target, document.project.name)
        return SaveResult(pending.target, backup_path)

    def _notify_used(self, path: Path, name: str) -> None:
        if self._on_project_used is None:
            return
        try:
            self._on_project_used(path, name)
        except Exception:
            # Efeito secundário (ex.: projetos recentes): nunca invalida abrir/salvar.
            _logger.warning("Falha ao registrar uso do projeto %s", path, exc_info=True)


def normalize_path(path: Path | str) -> Path:
    return Path(os.path.abspath(Path(path).expanduser()))


def with_project_extension(path: Path) -> Path:
    if path.suffix.lower() == PROJECT_EXTENSION:
        return path
    return path.with_name(path.name + PROJECT_EXTENSION)


def same_file(first: Path, second: Path) -> bool:
    # Windows não diferencia maiúsculas/minúsculas em caminhos.
    return path_key(os.path.abspath(first)) == path_key(os.path.abspath(second))
