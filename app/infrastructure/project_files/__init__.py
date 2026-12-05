"""Persistência de projetos no formato ``.aceclip``."""

from app.infrastructure.project_files.codec import (
    CURRENT_FORMAT_VERSION,
    document_to_project,
    project_to_document,
    read_format_version,
)
from app.infrastructure.project_files.errors import (
    ProjectFormatError,
    ProjectNotFoundError,
    ProjectReadError,
    ProjectStorageError,
    ProjectWriteError,
    UnsupportedProjectVersionError,
)
from app.infrastructure.project_files.repository import (
    MAX_PROJECT_FILE_BYTES,
    PROJECT_EXTENSION,
    JsonProjectRepository,
)

__all__ = [
    "CURRENT_FORMAT_VERSION",
    "MAX_PROJECT_FILE_BYTES",
    "PROJECT_EXTENSION",
    "JsonProjectRepository",
    "ProjectFormatError",
    "ProjectNotFoundError",
    "ProjectReadError",
    "ProjectStorageError",
    "ProjectWriteError",
    "UnsupportedProjectVersionError",
    "document_to_project",
    "project_to_document",
    "read_format_version",
]
