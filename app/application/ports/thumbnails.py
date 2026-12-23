"""Porta de miniaturas (implementada por ``FFmpegThumbnailer``)."""

from collections.abc import Callable
from fractions import Fraction
from pathlib import Path
from typing import Protocol

from app.domain.media import MediaSource


class ThumbnailProvider(Protocol):
    def frame_at(
        self,
        source: MediaSource,
        seconds: Fraction,
        check_cancelled: Callable[[], None] | None = None,
    ) -> Path | None:
        """Quadro pequeno no instante ``seconds`` da origem (tira no clipe). Como
        ``thumbnail``: None sem vídeo ou arquivo; ``ThumbnailError`` se falhar."""
        ...

    def picture(
        self,
        source: MediaSource,
        seconds: Fraction,
        check_cancelled: Callable[[], None] | None = None,
    ) -> Path | None:
        """Quadro grande no instante ``seconds`` (tela de enquadramento). Como ``frame_at``."""
        ...

    def thumbnail(
        self, source: MediaSource, check_cancelled: Callable[[], None] | None = None
    ) -> Path | None:
        """Caminho de uma imagem em cache, gerando-a se preciso.

        ``None`` se a mídia não tem vídeo ou o arquivo está ausente. Levanta
        ``ThumbnailError`` se o FFmpeg falhar. Bloqueia: chamar fora da thread da interface.
        """
        ...
