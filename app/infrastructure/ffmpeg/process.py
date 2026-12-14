"""Execução de processos externos: sem shell, com timeout e cancelamento."""

import subprocess
import sys
import time
from collections.abc import Callable, Sequence
from dataclasses import dataclass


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


def run_command(
    args: Sequence[str], timeout: float, check_cancelled: CancelCheck | None = None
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
            creationflags=_CREATION_FLAGS,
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
