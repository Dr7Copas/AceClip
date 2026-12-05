"""Execução curta de processos externos (sem shell, com timeout)."""

import subprocess
import sys
from collections.abc import Callable, Sequence
from dataclasses import dataclass


@dataclass(frozen=True)
class CommandResult:
    returncode: int
    stdout: str
    stderr: str


class CommandError(RuntimeError):
    """O processo não pôde ser executado ou excedeu o tempo limite."""


CommandRunner = Callable[[Sequence[str], float], CommandResult]

# Evita abrir uma janela de console por comando quando o app roda como GUI (--windowed).
_CREATION_FLAGS = getattr(subprocess, "CREATE_NO_WINDOW", 0) if sys.platform == "win32" else 0


def run_command(args: Sequence[str], timeout: float) -> CommandResult:
    """Executa ``args`` (lista de argumentos, nunca string de shell) e captura a saída."""
    try:
        completed = subprocess.run(
            list(args),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            check=False,
            creationflags=_CREATION_FLAGS,
        )
    except subprocess.TimeoutExpired as error:
        raise CommandError(f"Tempo limite de {timeout}s excedido: {args[0]}") from error
    except OSError as error:
        raise CommandError(f"Não foi possível executar {args[0]}: {error}") from error
    return CommandResult(completed.returncode, completed.stdout or "", completed.stderr or "")
