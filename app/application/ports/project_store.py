"""Porta de armazenamento de projetos (implementada por ``JsonProjectRepository``)."""

from pathlib import Path
from typing import Protocol

from app.domain.project import AceClipProject


class LoadedProjectFile(Protocol):
    @property
    def project(self) -> AceClipProject: ...

    @property
    def source_version(self) -> int: ...

    @property
    def migrated(self) -> bool: ...


class ProjectStore(Protocol):
    def open(self, path: Path) -> LoadedProjectFile: ...

    def save(self, project: AceClipProject, path: Path) -> None: ...

    def backup(self, path: Path, source_version: int) -> Path: ...
