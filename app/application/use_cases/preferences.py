"""Casos de uso de preferências: configurações e projetos recentes."""

import dataclasses
import logging
import os
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from app.application.ports import RecentProjectsStore, SettingsStore
from app.domain.errors import DomainValidationError
from app.domain.preferences import AppSettings, RecentProject, RecentProjects
from app.domain.project.project import utc_now

_logger = logging.getLogger(__name__)


class PreferencesOperationError(Exception):
    """Falha ao alterar preferências, com mensagem para o usuário."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


class SettingsUseCases:
    """Configurações atuais. Carrega uma vez (só leitura); grava apenas em ``update``."""

    def __init__(self, store: SettingsStore) -> None:
        self._store = store
        self._lock = threading.Lock()
        self._current = store.load_settings()

    @property
    def current(self) -> AppSettings:
        with self._lock:
            return self._current

    def update(self, **changes: Any) -> AppSettings:
        """Valida, grava e só então troca o valor em memória.

        Ex.: ``update(recent_projects_limit=5)``. Falha mantém o valor anterior.
        """
        with self._lock:
            try:
                updated = dataclasses.replace(self._current, **changes)
            except TypeError as error:  # campo inexistente
                raise PreferencesOperationError(f"Configuração desconhecida: {error}") from error
            except DomainValidationError as error:
                raise PreferencesOperationError(str(error)) from error
            if updated == self._current:
                return updated
            try:
                self._store.save_settings(updated)
            except OSError as error:
                raise PreferencesOperationError(str(error)) from error
            self._current = updated
        _logger.info("Configurações atualizadas: %s", ", ".join(sorted(changes)))
        return updated


@dataclass(frozen=True)
class RecentProjectEntry:
    path: Path
    name: str
    last_used_at: datetime
    exists: bool


class RecentProjectsUseCases:
    """Projetos recentes. Relê o arquivo antes de cada alteração (outra instância pode
    ter mudado a lista) e serializa alterações entre threads."""

    def __init__(
        self,
        store: RecentProjectsStore,
        limit: Callable[[], int],
        clock: Callable[[], datetime] = utc_now,
        exists: Callable[[Path], bool] = os.path.exists,
    ) -> None:
        self._store = store
        self._limit = limit
        self._clock = clock
        self._exists = exists
        self._lock = threading.Lock()

    def list(self) -> list[RecentProjectEntry]:
        """Mais recente primeiro; entradas de arquivos ausentes vêm com ``exists=False``."""
        recent = self._store.load_recent().truncated(self._limit())
        return [
            RecentProjectEntry(e.path, e.name, e.last_used_at, self._exists(e.path))
            for e in recent.entries
        ]

    def record(self, path: Path, name: str) -> None:
        try:
            entry = RecentProject(Path(path), name, self._clock())
        except DomainValidationError as error:
            raise PreferencesOperationError(str(error)) from error
        self._change(lambda recent: recent.record(entry, self._limit()))

    def remove(self, path: Path) -> None:
        self._change(lambda recent: recent.without(path))

    def clear(self) -> None:
        self._change(lambda recent: recent.truncated(0))

    def _change(self, apply: Callable[[RecentProjects], RecentProjects]) -> None:
        with self._lock:
            current = self._store.load_recent()
            updated = apply(current)
            if updated == current:
                return
            try:
                self._store.save_recent(updated)
            except OSError as error:
                raise PreferencesOperationError(str(error)) from error
