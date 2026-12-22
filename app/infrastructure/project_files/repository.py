"""Leitura e gravação de projetos em arquivos ``.aceclip`` (JSON UTF-8)."""

import contextlib
import json
import logging
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from app.domain.project import AceClipProject
from app.infrastructure.filesystem.atomic_write import atomic_write_bytes
from app.infrastructure.project_files.codec import document_to_project, project_to_document
from app.infrastructure.project_files.errors import (
    ProjectFormatError,
    ProjectNotFoundError,
    ProjectReadError,
    ProjectStorageError,
    ProjectWriteError,
)
from app.infrastructure.project_files.migrations import MigrationResult, migrate_to_current

PROJECT_EXTENSION = ".aceclip"
# Um projeto sem mídia embutida é pequeno; um limite evita carregar arquivos errados enormes.
MAX_PROJECT_FILE_BYTES = 50 * 1024 * 1024
MAX_BACKUP_ATTEMPTS = 100

_logger = logging.getLogger(__name__)

Migrator = Callable[[object, Path], MigrationResult]


@dataclass(frozen=True)
class LoadedProject:
    project: AceClipProject
    source_version: int
    migrated: bool  # True: salvar vai gravar no formato atual (versões antigas não abrem mais)


def encode_project(project: AceClipProject, base_dir: Path | None) -> bytes:
    """Os bytes exatos que ``save`` grava (o teste de referência usa esta função)."""
    document = project_to_document(project, base_dir)
    return (json.dumps(document, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


class JsonProjectRepository:
    def __init__(self, migrate: Migrator = migrate_to_current) -> None:
        self._migrate = migrate

    def save(self, project: AceClipProject, path: Path) -> None:
        _require_extension(path)
        self.write(self.encode(project, path), path)
        _logger.info("Projeto %s salvo em %s", project.project_id, path)

    def encode(self, project: AceClipProject, path: Path) -> bytes:
        """Rápido e sem disco: pode rodar na thread da interface (o projeto não é seguro
        entre threads); ``write`` grava depois, em background."""
        return encode_project(project, path.parent)

    def write(self, data: bytes, path: Path) -> None:
        _require_extension(path)
        if not path.parent.is_dir():
            raise ProjectWriteError(f"A pasta não existe: {path.parent}", path)
        if path.is_dir():
            raise ProjectWriteError(f"Já existe uma pasta com esse nome: {path}", path)
        try:
            atomic_write_bytes(path, data)
        except OSError as error:
            _logger.exception("Falha ao salvar projeto em %s", path)
            raise ProjectWriteError(
                f"Não foi possível salvar o projeto: {error.strerror or error}", path
            ) from error

    def backup(self, path: Path, source_version: int) -> Path:
        """Copia o arquivo para ``<nome>.v<versão>-backup.aceclip`` na mesma pasta, sem
        sobrescrever backups existentes (usa ``-2``, ``-3``... se preciso). Devolve o caminho."""
        _require_extension(path)
        data = _read_bytes(path)
        for attempt in range(1, MAX_BACKUP_ATTEMPTS + 1):
            suffix = "" if attempt == 1 else f"-{attempt}"
            target = path.with_name(
                f"{path.stem}.v{source_version}-backup{suffix}{PROJECT_EXTENSION}"
            )
            try:
                # "xb": criação exclusiva; nunca substitui um arquivo existente.
                with target.open("xb") as handle:
                    handle.write(data)
            except FileExistsError:
                continue
            except OSError as error:
                with contextlib.suppress(OSError):
                    target.unlink()  # não deixar backup incompleto
                raise ProjectWriteError(
                    f"Não foi possível criar o backup do projeto: {error.strerror or error}",
                    target,
                ) from error
            _logger.info("Backup do projeto criado em %s", target)
            return target
        raise ProjectWriteError(f"Backups demais para {path.name}; remova os antigos.", path)

    def load(self, path: Path) -> AceClipProject:
        return self.open(path).project

    def open(self, path: Path) -> LoadedProject:
        """Abre o projeto, migrando versões antigas do formato em memória.

        O arquivo em disco não é alterado; quem salvar decide se faz backup antes.
        """
        _require_extension(path)
        return self.decode(_read_bytes(path), path)

    def decode(self, raw: bytes, path: Path) -> LoadedProject:
        """Bytes de um projeto; ``path`` é onde ele mora (mensagens e caminhos relativos).
        A cópia de recuperação usa o arquivo original do usuário aqui."""
        try:
            # utf-8-sig: aceita arquivos editados à mão e salvos com BOM.
            data = json.loads(raw.decode("utf-8-sig"))
        except UnicodeDecodeError as error:
            raise ProjectFormatError("O arquivo não está em UTF-8.", path) from error
        except json.JSONDecodeError as error:
            raise ProjectFormatError(
                f"O arquivo está corrompido (JSON inválido na linha {error.lineno}).", path
            ) from error

        migration = self._migrate(data, path)
        project = document_to_project(migration.document, path)
        if migration.migrated:
            _logger.info(
                "Projeto %s migrado do formato %s (etapas: %s)",
                project.project_id,
                migration.source_version,
                migration.applied,
            )
        _logger.info("Projeto %s aberto de %s", project.project_id, path)
        return LoadedProject(project, migration.source_version, migration.migrated)


def _require_extension(path: Path) -> None:
    if path.suffix.lower() != PROJECT_EXTENSION:
        raise ProjectStorageError(
            f"Projetos do AceClip usam a extensão {PROJECT_EXTENSION}: {path.name}", path
        )


def _read_bytes(path: Path) -> bytes:
    if not path.is_file():
        raise ProjectNotFoundError(f"Projeto não encontrado: {path}", path)
    try:
        size = path.stat().st_size
        if size > MAX_PROJECT_FILE_BYTES:
            raise ProjectReadError(
                f"Arquivo grande demais para um projeto ({size // (1024 * 1024)} MB).", path
            )
        return path.read_bytes()
    except FileNotFoundError as error:
        raise ProjectNotFoundError(f"Projeto não encontrado: {path}", path) from error
    except OSError as error:
        raise ProjectReadError(
            f"Não foi possível ler o projeto: {error.strerror or error}", path
        ) from error
