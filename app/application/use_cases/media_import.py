"""Leitura de arquivos escolhidos para importar (roda em tarefa de background).

Só lê: quem coloca as mídias no projeto é o ``Workspace``, na thread da interface.
"""

import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path

from app.application.ports import MediaProber
from app.domain.media import MediaProbeError, MediaSource

# (arquivos já lidos, total, nome do próximo)
ImportProgress = Callable[[int, int, str], None]

_logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ImportFailure:
    path: Path
    message: str


@dataclass(frozen=True)
class ImportBatch:
    sources: tuple[MediaSource, ...]
    failures: tuple[ImportFailure, ...]


class MediaImporter:
    def __init__(self, prober: MediaProber | None, unavailable_reason: str = "") -> None:
        self._prober = prober
        self.unavailable_reason = unavailable_reason

    @property
    def available(self) -> bool:
        return self._prober is not None

    def read(
        self,
        paths: Sequence[Path],
        report: ImportProgress = lambda done, total, name: None,
        check_cancelled: Callable[[], None] = lambda: None,
    ) -> ImportBatch:
        """Um arquivo com problema não impede os outros. ``check_cancelled`` pode levantar."""
        if self._prober is None:
            raise MediaProbeError(self.unavailable_reason or "Importação indisponível.")
        sources: list[MediaSource] = []
        failures: list[ImportFailure] = []
        for done, path in enumerate(paths):
            check_cancelled()  # entre arquivos; durante a leitura, o próprio probe consulta
            report(done, len(paths), path.name)
            try:
                sources.append(self._prober.probe(path, check_cancelled))
            except MediaProbeError as error:
                failures.append(ImportFailure(path, error.message))
            except Exception:
                check_cancelled()  # cancelamento durante a leitura: propaga em vez de registrar
                _logger.exception("Falha inesperada ao ler %s", path)
                failures.append(ImportFailure(path, "Erro inesperado (veja o log)."))
        check_cancelled()
        return ImportBatch(tuple(sources), tuple(failures))
