"""Porta da leitura de quadros pequenos em cinza (implementada por ``FFmpegFrameReader``)."""

from collections.abc import Callable
from typing import Protocol

from app.domain.media import MediaSource


class FrameReader(Protocol):
    def read(
        self,
        source: MediaSource,
        start: float,
        seconds: float,
        rate: float,
        check_cancelled: Callable[[], None] | None = None,
    ) -> tuple[bytes, ...]:
        """Quadros do trecho (segundos do arquivo) no tamanho de ``app.domain.movement``.
        Levanta ``ThumbnailError`` com mensagem pronta. Bloqueia: chamar em background."""
        ...
