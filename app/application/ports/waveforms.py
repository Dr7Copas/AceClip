"""Porta de formas de onda (implementada por ``FFmpegWaveforms``)."""

from collections.abc import Callable
from typing import Protocol

from app.domain.media import MediaSource

PEAKS_PER_SECOND = 100


class WaveformProvider(Protocol):
    def peaks(
        self,
        source: MediaSource,
        stream_index: int,
        check_cancelled: Callable[[], None] | None = None,
    ) -> bytes | None:
        """``PEAKS_PER_SECOND`` bytes (0–255) por segundo da origem; None sem arquivo.

        Levanta ``ThumbnailError`` se o FFmpeg falhar. Bloqueia: chamar em background."""
        ...
