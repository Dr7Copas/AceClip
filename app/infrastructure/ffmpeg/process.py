"""Execução de processos externos: sem shell, com timeout e cancelamento."""

import queue
import subprocess
import sys
import threading
import time
from collections import deque
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class CommandResult:
    returncode: int
    stdout: str
    stderr: str


class CommandError(RuntimeError):
    """O processo não pôde ser executado ou excedeu o tempo limite."""


# Levanta a exceção de cancelamento do chamador (ex.: ``TaskContext.raise_if_cancelled``).
CancelCheck = Callable[[], None]
# (args, timeout[, check_cancelled])
CommandRunner = Callable[..., CommandResult]

POLL_SECONDS = 0.05
TERMINATE_TIMEOUT_SECONDS = 3.0

# Evita abrir uma janela de console por comando quando o app roda como GUI (--windowed).
_CREATION_FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0

# Trabalho que não pode atrapalhar o que está tocando.
_LOW_PRIORITY = getattr(subprocess, "BELOW_NORMAL_PRIORITY_CLASS", 0)


def run_command(
    args: Sequence[str],
    timeout: float,
    check_cancelled: CancelCheck | None = None,
    cwd: Path | None = None,
    low_priority: bool = False,
) -> CommandResult:
    """Executa ``args`` (lista de argumentos, nunca string de shell) e captura a saída.

    Enquanto o processo roda, ``check_cancelled`` é consultado; se levantar, o processo é
    encerrado e a exceção segue para quem chamou.
    """
    try:
        process = subprocess.Popen(
            list(args),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=_CREATION_FLAGS | (_LOW_PRIORITY if low_priority else 0),
            cwd=cwd,
        )
    except OSError as error:
        raise CommandError(f"Não foi possível executar {args[0]}: {error}") from error

    deadline = time.monotonic() + timeout
    try:
        while True:
            if check_cancelled is not None:
                check_cancelled()
            try:
                # communicate esvazia stdout e stderr juntos: o processo nunca trava no pipe.
                stdout, stderr = process.communicate(timeout=POLL_SECONDS)
                break
            except subprocess.TimeoutExpired:
                if time.monotonic() > deadline:
                    raise CommandError(f"Tempo limite de {timeout}s excedido: {args[0]}") from None
    finally:
        if process.poll() is None:
            _stop(process)
    return CommandResult(process.returncode, stdout or "", stderr or "")


def _stop(process: subprocess.Popen) -> None:
    process.terminate()
    try:
        process.communicate(timeout=TERMINATE_TIMEOUT_SECONDS)
    except subprocess.TimeoutExpired:
        process.kill()
        process.communicate()


STDERR_TAIL_LINES = 200


def run_streaming(
    args: Sequence[str],
    on_line: Callable[[str], None],
    check_cancelled: CancelCheck | None = None,
    stall_timeout: float = 120.0,
    cwd: Path | None = None,
) -> CommandResult:
    """Para processos longos: entrega cada linha da saída enquanto ele roda.

    ``on_line`` roda na thread de quem chamou. stderr é esvaziado em paralelo (só o final é
    guardado). Sem nenhuma linha por ``stall_timeout`` segundos, o processo é encerrado.
    ``stdout`` do resultado vem vazio.
    """
    try:
        process = subprocess.Popen(
            list(args),
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            creationflags=_CREATION_FLAGS,
            cwd=cwd,
        )
    except OSError as error:
        raise CommandError(f"Não foi possível executar {args[0]}: {error}") from error

    lines: queue.Queue[str | None] = queue.Queue()
    errors: deque[str] = deque(maxlen=STDERR_TAIL_LINES)

    def read_output() -> None:
        for line in process.stdout:
            lines.put(line.rstrip("\n"))
        lines.put(None)

    def read_errors() -> None:
        errors.extend(process.stderr)

    readers = [
        threading.Thread(target=read_output, daemon=True),
        threading.Thread(target=read_errors, daemon=True),
    ]
    for reader in readers:
        reader.start()

    last_output = time.monotonic()
    try:
        while True:
            if check_cancelled is not None:
                check_cancelled()
            try:
                line = lines.get(timeout=POLL_SECONDS)
            except queue.Empty:
                if time.monotonic() - last_output > stall_timeout:
                    raise CommandError(f"Sem progresso por {stall_timeout}s: {args[0]}") from None
                continue
            if line is None:
                break
            last_output = time.monotonic()
            on_line(line)
        process.wait(timeout=stall_timeout)
    except subprocess.TimeoutExpired as error:
        raise CommandError(f"O processo não terminou: {args[0]}") from error
    finally:
        if process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=TERMINATE_TIMEOUT_SECONDS)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
        for reader in readers:
            reader.join(timeout=TERMINATE_TIMEOUT_SECONDS)
        process.stdout.close()
        process.stderr.close()
    return CommandResult(process.returncode, "", "".join(errors))
