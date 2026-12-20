"""Porta de análise de mídia para destaques (implementada por ``FFmpegMediaAnalyzer``)."""

from collections.abc import Callable
from typing import Protocol

from app.domain.highlights import MediaSignals
from app.domain.media import MediaSource


class MediaAnalyzer(Protocol):
    def analyze(
        self,
        source: MediaSource,
        on_progress: Callable[[float], None] = ...,
        check_cancelled: Callable[[], None] | None = None,
    ) -> MediaSignals:
        """Sinais de volume, silêncio e cenas (em cache). ``on_progress`` recebe 0–1.

        Levanta ``AnalysisError`` com mensagem pronta. Bloqueia: chamar em background."""
        ...
