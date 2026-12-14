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
from app.infrastructure.project_files.migrations import (
    MIGRATIONS,
    MigrationResult,
    check_migration_chain,
    migrate_to_current,
)
from app.infrastructure.project_files.repository import (
    MAX_PROJECT_FILE_BYTES,
    PROJECT_EXTENSION,
    JsonProjectRepository,
    LoadedProject,
    encode_project,
)

__all__ = [
    "CURRENT_FORMAT_VERSION",
    "MAX_PROJECT_FILE_BYTES",
    "MIGRATIONS",
    "PROJECT_EXTENSION",
    "JsonProjectRepository",
    "LoadedProject",
    "MigrationResult",
    "ProjectFormatError",
    "ProjectNotFoundError",
    "ProjectReadError",
    "ProjectStorageError",
    "ProjectWriteError",
    "UnsupportedProjectVersionError",
    "check_migration_chain",
    "document_to_project",
    "encode_project",
    "migrate_to_current",
    "project_to_document",
    "read_format_version",
]
