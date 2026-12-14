"""Porta de leitura de metadados de mídia (implementada por ``FFprobeMediaProber``)."""

from pathlib import Path
from typing import Protocol

from app.domain.media import MediaSource


class MediaProber(Protocol):
    def probe(self, path: Path) -> MediaSource:
        """Lê o arquivo (sem alterá-lo) e devolve um ``MediaSource`` com ID novo.

        Levanta ``MediaProbeError`` se o arquivo não existir ou não for mídia utilizável.
        Bloqueia enquanto lê: chamar fora da thread da interface.
        """
        ...
