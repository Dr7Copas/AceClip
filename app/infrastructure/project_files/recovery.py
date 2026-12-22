"""Cópias de recuperação em ``<dados>/recuperacao`` (Etapa 7.4).

Uma por sessão do app (não há trava de instância única): ``<chave>.aceclip`` e
``<chave>.json`` com o processo, o nome, o arquivo original e a versão de formato que
pede backup. Nunca ao lado do ``.aceclip`` do usuário. Caminhos relativos de mídia são
gravados em relação ao original, e lidos de novo a partir dele.

Gravar e descartar compartilham um contador: uma cópia feita antes de um descarte (o
usuário salvou enquanto ela era gravada) não é gravada depois dele.
"""

import contextlib
import json
import logging
import os
import threading
import time
import uuid
from collections.abc import Callable
from pathlib import Path

from app.domain.project import AceClipProject
from app.domain.recovery import RecoveryEntry, RecoveryError, RecoverySnapshot
from app.infrastructure.filesystem.atomic_write import atomic_write_bytes
from app.infrastructure.filesystem.leftovers import pid_alive
from app.infrastructure.project_files.errors import ProjectStorageError
from app.infrastructure.project_files.repository import (
    JsonProjectRepository,
    LoadedProject,
    encode_project,
)

RECOVERY_FOLDER = "recuperacao"

_logger = logging.getLogger(__name__)


class FileRecoveryStore:
    def __init__(
        self,
        folder: Path,
        *,
        alive: Callable[[int, float | None], bool] = pid_alive,
        repository: JsonProjectRepository | None = None,
    ) -> None:
        self._folder = folder
        self._alive = alive
        self._repository = repository or JsonProjectRepository()
        self._key = f"{os.getpid()}-{uuid.uuid4().hex[:8]}"
        self._started = time.time()
        self._generation = 0
        self._lock = threading.Lock()

    # --- esta sessão ---
    def snapshot(
        self, project: AceClipProject, original: Path | None, pending_backup_version: int | None
    ) -> RecoverySnapshot:
        data = encode_project(project, original.parent if original else None)
        with self._lock:
            generation = self._generation
        return RecoverySnapshot(data, project.name, original, pending_backup_version, generation)

    def write(self, snapshot: RecoverySnapshot) -> bool:
        """Em background. Devolve False se a cópia foi descartada antes de gravar."""
        meta = {
            "pid": os.getpid(), "started": self._started, "written_at": time.time(),
            "name": snapshot.name,
            "original": str(snapshot.original) if snapshot.original else None,
            "pending_backup_version": snapshot.pending_backup_version,
        }  # fmt: skip
        with self._lock:
            if snapshot.generation != self._generation:
                return False
            self._folder.mkdir(parents=True, exist_ok=True)
            atomic_write_bytes(self._project_file(self._key), snapshot.data)
            atomic_write_bytes(self._meta_file(self._key), json.dumps(meta).encode("utf-8"))
        return True

    def discard(self) -> None:
        """Nada por salvar (salvou, desfez até o salvo, fechou): a cópia sai."""
        with self._lock:
            self._generation += 1
            self._remove(self._key)

    # --- cópias de outras sessões ---
    def leftovers(self) -> list[RecoveryEntry]:
        """Cópias de AceClips que não fecharam direito, a mais nova primeiro. A de um
        AceClip ainda aberto não aparece; uma ilegível fica onde está (registrada no log)."""
        found = []
        with contextlib.suppress(OSError):
            for meta_file in self._folder.glob("*.json"):
                key = meta_file.stem
                if key == self._key or not self._project_file(key).is_file():
                    continue
                try:
                    meta = json.loads(meta_file.read_text(encoding="utf-8"))
                    pid, started = meta["pid"], meta.get("started")
                    if not isinstance(pid, int):
                        raise TypeError("pid")
                    if self._alive(pid, started if isinstance(started, (int, float)) else None):
                        continue
                    original = meta.get("original")
                    pending = meta.get("pending_backup_version")
                    saved_at = None
                    if original and Path(original).is_file():
                        saved_at = Path(original).stat().st_mtime
                    else:
                        pending = None  # sem o arquivo antigo, não há o que guardar em backup
                    found.append(RecoveryEntry(
                        key, str(meta["name"]), Path(original) if original else None,
                        pending if isinstance(pending, int) else None,
                        float(meta["written_at"]), saved_at,
                    ))  # fmt: skip
                except (OSError, ValueError, KeyError, TypeError) as error:
                    _logger.warning("Cópia de recuperação ilegível (%s): %s", meta_file, error)
        return sorted(found, key=lambda entry: entry.written_at, reverse=True)

    def load(self, entry: RecoveryEntry) -> LoadedProject:
        path = self._project_file(entry.key)
        try:
            raw = path.read_bytes()
            # o original é a base dos caminhos relativos (não a pasta de recuperação)
            location = entry.original or path
            return self._repository.decode(raw, location)
        except (OSError, ProjectStorageError) as error:
            raise RecoveryError(f"Não foi possível ler a cópia de recuperação: {error}") from error

    def remove(self, entry: RecoveryEntry) -> None:
        with self._lock:
            self._remove(entry.key)

    def _remove(self, key: str) -> None:
        for path in (self._project_file(key), self._meta_file(key)):
            try:
                path.unlink(missing_ok=True)
            except OSError as error:
                _logger.warning("Cópia de recuperação não apagada (%s): %s", path, error)

    def _project_file(self, key: str) -> Path:
        return self._folder / f"{key}.aceclip"

    def _meta_file(self, key: str) -> Path:
        return self._folder / f"{key}.json"
