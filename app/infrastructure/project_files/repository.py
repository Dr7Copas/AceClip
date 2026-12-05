"""Leitura e gravação de projetos em arquivos ``.aceclip`` (JSON UTF-8)."""

import json
import logging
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

PROJECT_EXTENSION = ".aceclip"
# Um projeto sem mídia embutida é pequeno; um limite evita carregar arquivos errados enormes.
MAX_PROJECT_FILE_BYTES = 50 * 1024 * 1024

_logger = logging.getLogger(__name__)


class JsonProjectRepository:
    def save(self, project: AceClipProject, path: Path) -> None:
        _require_extension(path)
        if not path.parent.is_dir():
            raise ProjectWriteError(f"A pasta não existe: {path.parent}", path)
        if path.is_dir():
            raise ProjectWriteError(f"Já existe uma pasta com esse nome: {path}", path)

        text = json.dumps(project_to_document(project), ensure_ascii=False, indent=2) + "\n"
        try:
            atomic_write_bytes(path, text.encode("utf-8"))
        except OSError as error:
            _logger.exception("Falha ao salvar projeto em %s", path)
            raise ProjectWriteError(
                f"Não foi possível salvar o projeto: {error.strerror or error}", path
            ) from error
        _logger.info("Projeto %s salvo em %s", project.project_id, path)

    def load(self, path: Path) -> AceClipProject:
        _require_extension(path)
        raw = _read_bytes(path)
        try:
            # utf-8-sig: aceita arquivos editados à mão e salvos com BOM.
            data = json.loads(raw.decode("utf-8-sig"))
        except UnicodeDecodeError as error:
            raise ProjectFormatError("O arquivo não está em UTF-8.", path) from error
        except json.JSONDecodeError as error:
            raise ProjectFormatError(
                f"O arquivo está corrompido (JSON inválido na linha {error.lineno}).", path
            ) from error

        project = document_to_project(data, path)
        _logger.info("Projeto %s aberto de %s", project.project_id, path)
        return project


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
