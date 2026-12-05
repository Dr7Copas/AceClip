"""Gravação atômica de arquivos: o destino fica com o conteúdo antigo ou com o novo,
nunca com um arquivo pela metade (queda de energia, erro de disco, travamento)."""

import contextlib
import os
import tempfile
import time
from collections.abc import Callable
from pathlib import Path

# No Windows, antivírus/indexador podem segurar o arquivo por instantes e o
# os.replace falhar com PermissionError; algumas novas tentativas resolvem.
REPLACE_ATTEMPTS = 5
REPLACE_RETRY_DELAY_SECONDS = 0.1


def atomic_write_bytes(
    path: Path,
    data: bytes,
    *,
    replace: Callable[[str, str], None] | None = None,
    sleep: Callable[[float], None] | None = None,
) -> None:
    """Grava ``data`` em um temporário na mesma pasta, faz ``fsync`` e substitui ``path``.

    Levanta ``OSError`` se falhar; nesse caso o temporário é removido e ``path`` não muda.
    A pasta de destino precisa existir.
    """
    directory = path.parent
    handle = tempfile.NamedTemporaryFile(  # noqa: SIM115 - fechado manualmente antes do replace
        mode="wb", dir=directory, prefix=f".{path.name}.", suffix=".tmp", delete=False
    )
    temp_path = handle.name
    try:
        with handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        # Resolvidos na chamada (não na definição) para permitir substituição em testes.
        _replace_with_retry(temp_path, str(path), replace or os.replace, sleep or time.sleep)
    except BaseException:
        with contextlib.suppress(OSError):
            os.remove(temp_path)
        raise


def _replace_with_retry(
    source: str,
    target: str,
    replace: Callable[[str, str], None],
    sleep: Callable[[float], None],
) -> None:
    for attempt in range(1, REPLACE_ATTEMPTS + 1):
        try:
            replace(source, target)
            return
        except PermissionError:
            if attempt == REPLACE_ATTEMPTS:
                raise
            sleep(REPLACE_RETRY_DELAY_SECONDS * attempt)
