"""Mapa da música de uma mídia (andamento, batidas e volume por batida), pela porta."""

from collections.abc import Callable

from app.application.ports.music_analysis import MusicAnalyzer
from app.domain.media import MediaSource
from app.domain.music import MusicAnalysisError, MusicMap


class MusicAnalysis:
    def __init__(self, analyzer: MusicAnalyzer | None, unavailable_reason: str | None = None):
        self._analyzer = analyzer
        self._reason = unavailable_reason or "Análise de música indisponível."

    @property
    def available(self) -> bool:
        return self._analyzer is not None

    @property
    def unavailable_reason(self) -> str | None:
        return None if self.available else self._reason

    def analyze(
        self,
        source: MediaSource,
        on_progress: Callable[[float], None] = lambda fraction: None,
        check_cancelled: Callable[[], None] = lambda: None,
    ) -> MusicMap:
        """Roda em background (segundos; em cache depois da primeira vez). Levanta
        ``MusicAnalysisError`` com mensagem pronta."""
        if self._analyzer is None:
            raise MusicAnalysisError(self._reason)
        return self._analyzer.analyze(source, on_progress, check_cancelled)

    def cached(self, source: MediaSource) -> MusicMap | None:
        """Mapa já analisado antes (cache), sem rodar nada pesado: serve ao reabrir o projeto."""
        return None if self._analyzer is None else self._analyzer.cached(source)
