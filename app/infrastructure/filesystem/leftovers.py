"""Sobras de execuções interrompidas (app fechado à força, queda de energia).

Ao lado do vídeo exportado: a exportação anota a pasta de trabalho e o temporário num
registro na pasta de dados antes de começar e tira a anotação no fim. Ao abrir, só o que
está anotado, com o nome exato desses padrões e de um processo que já acabou, é apagado:
nada é procurado nas pastas do usuário.

Na pasta temporária do sistema e no cache: pastas ``aceclip-*`` e arquivos ``.*.tmp.*``
com mais de um dia (bem mais que qualquer exportação: outro AceClip aberto não perde nada).
"""

import contextlib
import json
import logging
import os
import re
import shutil
import sys
import threading
import time
import uuid
from dataclasses import dataclass
from pathlib import Path

from app.infrastructure.filesystem.atomic_write import atomic_write_bytes

JOURNAL_FILE = "exportacoes_em_andamento.json"
MAX_AGE_SECONDS = 24 * 3600
WORK_DIR = re.compile(r"\.aceclip-render-[^\\/]+")
TEMP_OUTPUT = re.compile(r"\..+\.[0-9a-f]{32}\.tmp\.mp4")
CACHE_TEMP = re.compile(r"\..+\.tmp\.[a-z0-9]+")
SYSTEM_TEMP = re.compile(r"aceclip-[a-z]+-.+")

_logger = logging.getLogger(__name__)


def pid_alive(pid: int, since: float | None = None) -> bool:
    """O processo ainda existe e é o mesmo: no Windows, um número reaproveitado por um
    processo criado depois de ``since`` (horário da anotação) conta como acabado."""
    if sys.platform != "win32":
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        return True
    import ctypes

    kernel = ctypes.windll.kernel32
    handle = kernel.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    if not handle:
        return ctypes.GetLastError() == 5  # acesso negado: existe, de outro usuário
    try:
        code = ctypes.c_ulong()
        if not (kernel.GetExitCodeProcess(handle, ctypes.byref(code)) and code.value == 259):
            return False
        if since is None:
            return True
        times = [ctypes.c_ulonglong() for _ in range(4)]
        if not kernel.GetProcessTimes(handle, *(ctypes.byref(t) for t in times)):
            return True
        # FILETIME: centenas de nanossegundos desde 1601
        created = times[0].value / 10_000_000 - 11_644_473_600
        return created <= since + 1
    finally:
        kernel.CloseHandle(handle)


class RenderJournal:
    """Registro das exportações em andamento (falhar aqui nunca impede a exportação)."""

    def __init__(self, folder: Path) -> None:
        self._path = folder / JOURNAL_FILE
        self._lock = threading.Lock()

    def begin(self, paths: list[Path]) -> str:
        token = uuid.uuid4().hex
        entry = {
            "id": token, "pid": os.getpid(), "started": time.time(),
            "paths": [str(p) for p in paths],
        }  # fmt: skip
        with self._lock:
            self._write([*self.entries(), entry])
        return token

    def end(self, token: str) -> None:
        with self._lock:
            self._write([e for e in self.entries() if e.get("id") != token])

    def entries(self) -> list[dict]:
        try:
            data = json.loads(self._path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return []
        return [e for e in data if isinstance(e, dict)] if isinstance(data, list) else []

    def replace(self, entries: list[dict]) -> None:
        with self._lock:
            self._write(entries)

    def forget(self, tokens: set[str]) -> None:
        """Tira só estas anotações (uma exportação que começou no meio fica)."""
        with self._lock:
            self._write([e for e in self.entries() if e.get("id") not in tokens])

    def _write(self, entries: list[dict]) -> None:
        try:
            if not entries:
                self._path.unlink(missing_ok=True)
                return
            self._path.parent.mkdir(parents=True, exist_ok=True)
            atomic_write_bytes(self._path, json.dumps(entries, ensure_ascii=False).encode())
        except OSError as error:
            _logger.warning("Registro de exportações não gravado: %s", error)


@dataclass(frozen=True)
class CleanupReport:
    removed: int
    freed_bytes: int


def clean_leftovers(
    journal: RenderJournal,
    temp_dir: Path,
    cache_dir: Path,
    *,
    now: float | None = None,
    alive=pid_alive,
) -> CleanupReport:
    """Roda em background ao abrir o app (um caminho anotado pode estar num disco lento)."""
    now = time.time() if now is None else now
    removed, freed = 0, 0

    def remove(path: Path) -> None:
        nonlocal removed, freed
        size = _size(path)
        try:
            if path.is_dir():
                shutil.rmtree(path)
            else:
                path.unlink()
        except OSError as error:
            _logger.warning("Sobra não apagada (%s): %s", path, error)
            return
        removed, freed = removed + 1, freed + size

    done: set[str] = set()
    for entry in journal.entries():
        pid, started = entry.get("pid"), entry.get("started")
        since = started if isinstance(started, (int, float)) else None
        if not isinstance(pid, int) or alive(pid, since):
            continue  # outro AceClip ainda exportando (ou registro estranho): fica anotada
        done.add(entry.get("id"))
        for raw in entry.get("paths", []):
            path = Path(raw) if isinstance(raw, str) else None
            if path is None or not path.is_absolute():
                continue
            pattern = WORK_DIR if path.suffix != ".mp4" else TEMP_OUTPUT
            if pattern.fullmatch(path.name) and path.exists():
                remove(path)
    journal.forget(done)

    def old(path: Path) -> bool:
        with contextlib.suppress(OSError):
            return now - path.stat().st_mtime > MAX_AGE_SECONDS
        return False

    with contextlib.suppress(OSError):
        for path in temp_dir.iterdir():
            if path.is_dir() and SYSTEM_TEMP.fullmatch(path.name) and old(path):
                remove(path)
    if cache_dir.is_dir():
        for path in cache_dir.rglob(".*.tmp.*"):
            if path.is_file() and CACHE_TEMP.fullmatch(path.name) and old(path):
                remove(path)
    if removed:
        _logger.info("Sobras apagadas: %d (%.1f MB)", removed, freed / 2**20)
    return CleanupReport(removed, freed)


def _size(path: Path) -> int:
    try:
        if path.is_file():
            return path.stat().st_size
        return sum(f.stat().st_size for f in path.rglob("*") if f.is_file())
    except OSError:
        return 0
