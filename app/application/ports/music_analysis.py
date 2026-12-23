"""Porta da análise musical (implementada por ``FFmpegMusicAnalyzer``)."""

from collections.abc import Callable
from typing import Protocol

from app.domain.media import MediaSource
from app.domain.music import MusicMap


class MusicAnalyzer(Protocol):
    def analyze(
        self,
        source: MediaSource,
        stream_index: int,
        check_cancelled: Callable[[], None] | None = None,
    ) -> MusicMap:
        """Andamento e batidas de uma faixa de áudio (em cache). Levanta
        ``MusicAnalysisError`` com mensagem pronta. Bloqueia: chamar em background."""
        ...
