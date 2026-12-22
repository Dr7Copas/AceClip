"""Arquivos de preferências em ``config_dir``: ``settings.json`` e ``recent_projects.json``.

Contrato (portas em ``app/application/ports/preferences_store.py``):
- ler nunca levanta: arquivo ausente, ilegível ou inválido dá o valor padrão.
  Arquivo inválido é preservado com outro nome (``*.corrupt.json``) e registrado no log;
  arquivo de versão mais nova é mantido intacto e não é sobrescrito nesta sessão.
- gravar é atômico; falhas levantam ``PreferencesWriteError`` (subclasse de ``OSError``).
"""

import json
import logging
import threading
from collections.abc import Callable
from pathlib import Path
from typing import Any, TypeVar

from pydantic import ValidationError

from app.domain.errors import DomainValidationError
from app.domain.preferences import AppSettings, RecentProjects
from app.infrastructure.filesystem.atomic_write import atomic_write_bytes
from app.infrastructure.preferences.codec import (
    RECENT_FORMAT,
    RECENT_VERSION,
    SETTINGS_FORMAT,
    SETTINGS_VERSION,
    document_to_recent,
    document_to_settings,
    recent_to_document,
    settings_to_document,
)

SETTINGS_FILE = "settings.json"
RECENT_PROJECTS_FILE = "recent_projects.json"
MAX_QUARANTINE_ATTEMPTS = 100

T = TypeVar("T")

_logger = logging.getLogger(__name__)


class PreferencesWriteError(OSError):
    """Falha ao gravar preferências (mensagem pronta para o usuário)."""


class _InvalidFile(Exception):
    pass


class _FutureVersion(Exception):
    pass


class JsonPreferencesStore:
    def __init__(self, config_dir: Path) -> None:
        self._config_dir = config_dir
        self._protected: set[Path] = set()  # arquivos de versão mais nova: não sobrescrever
        self._lock = threading.Lock()

    @property
    def settings_path(self) -> Path:
        return self._config_dir / SETTINGS_FILE

    @property
    def recent_projects_path(self) -> Path:
        return self._config_dir / RECENT_PROJECTS_FILE

    def load_settings(self) -> AppSettings:
        return self._load(
            self.settings_path, SETTINGS_FORMAT, SETTINGS_VERSION, document_to_settings, AppSettings
        )

    def save_settings(self, settings: AppSettings) -> None:
        self._save(self.settings_path, settings_to_document(settings))

    def load_recent(self) -> RecentProjects:
        return self._load(
            self.recent_projects_path, RECENT_FORMAT, RECENT_VERSION, document_to_recent,
            RecentProjects,
        )  # fmt: skip

    def save_recent(self, recent: RecentProjects) -> None:
        self._save(self.recent_projects_path, recent_to_document(recent))

    # --- interno ---
    def _load(
        self,
        path: Path,
        format_name: str,
        newest: int,
        decode: Callable[[Any], T],
        default: Callable[[], T],
    ) -> T:
        try:
            raw = path.read_bytes()
        except FileNotFoundError:
            return default()
        except OSError as error:
            _logger.warning("Não foi possível ler %s (%s); usando padrões", path, error)
            return default()
        try:
            return self._decode(raw, format_name, newest, decode)
        except _FutureVersion as error:
            with self._lock:
                self._protected.add(path)
            _logger.warning(
                "%s foi criado por uma versão mais nova do AceClip (%s); usando padrões "
                "sem sobrescrever o arquivo",
                path,
                error,
            )
        except _InvalidFile as error:
            kept = _quarantine(path)
            _logger.warning(
                "%s inválido (%s); usando padrões. Cópia preservada em %s", path, error, kept
            )
        return default()

    @staticmethod
    def _decode(raw: bytes, format_name: str, newest: int, decode: Callable[[Any], T]) -> T:
        try:
            data = json.loads(raw.decode("utf-8-sig"))
        except (UnicodeDecodeError, json.JSONDecodeError) as error:
            raise _InvalidFile(f"JSON ilegível: {error}") from error
        if not isinstance(data, dict) or data.get("format_name") != format_name:
            raise _InvalidFile("não é um arquivo de preferências do AceClip")
        version = data.get("format_version")
        if isinstance(version, bool) or not isinstance(version, int) or version < 1:
            raise _InvalidFile(f"format_version inválida: {version!r}")
        if version > newest:
            raise _FutureVersion(f"versão {version}")
        try:
            return decode(data)
        except (ValidationError, DomainValidationError, ValueError) as error:
            raise _InvalidFile(str(error).splitlines()[0]) from error

    def _save(self, path: Path, document: dict[str, Any]) -> None:
        with self._lock:
            protected = path in self._protected
        if protected:
            raise PreferencesWriteError(
                f"{path.name} é de uma versão mais nova do AceClip e não foi sobrescrito."
            )
        data = (json.dumps(document, ensure_ascii=False, indent=2) + "\n").encode("utf-8")
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_bytes(path, data)
        except OSError as error:
            raise PreferencesWriteError(
                f"Não foi possível salvar {path.name}: {error.strerror or error}"
            ) from error


def _quarantine(path: Path) -> Path | None:
    """Renomeia o arquivo inválido sem sobrescrever nada; devolve o novo caminho."""
    for attempt in range(1, MAX_QUARANTINE_ATTEMPTS + 1):
        suffix = "" if attempt == 1 else f"-{attempt}"
        target = path.with_name(f"{path.stem}.corrupt{suffix}{path.suffix}")
        if target.exists():
            continue
        try:
            path.rename(target)  # no Windows, rename falha se o destino existir
        except FileExistsError:
            continue
        except OSError as error:
            _logger.warning("Não foi possível preservar %s: %s", path, error)
            return None
        return target
    return None
