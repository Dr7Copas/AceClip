"""Porta de miniaturas (implementada por ``FFmpegThumbnailer``)."""

from collections.abc import Callable
from pathlib import Path
from typing import Protocol

from app.domain.media import MediaSource


class ThumbnailProvider(Protocol):
    def thumbnail(
        self, source: MediaSource, check_cancelled: Callable[[], None] | None = None
    ) -> Path | None:
        """Caminho de uma imagem em cache, gerando-a se preciso.

        ``None`` se a mídia não tem vídeo ou o arquivo está ausente. Levanta
        ``ThumbnailError`` se o FFmpeg falhar. Bloqueia: chamar fora da thread da interface.
        """
        ...
