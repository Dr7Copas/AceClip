"""Sugere destaques de uma mídia: mede os sinais (porta) e pontua (domínio)."""

from collections.abc import Callable

from app.application.ports.media_analysis import MediaAnalyzer
from app.domain.highlights import AnalysisError, Highlight, HighlightParams, score_highlights
from app.domain.media import MediaSource


class HighlightFinder:
    def __init__(self, analyzer: MediaAnalyzer | None, unavailable_reason: str | None = None):
        self._analyzer = analyzer
        self.unavailable_reason = (
            None if analyzer else unavailable_reason or "Análise indisponível."
        )

    @property
    def available(self) -> bool:
        return self._analyzer is not None

    def find(
        self,
        source: MediaSource,
        params: HighlightParams | None = None,
        on_progress: Callable[[float], None] = lambda fraction: None,
        check_cancelled: Callable[[], None] = lambda: None,
    ) -> tuple[Highlight, ...]:
        """Roda em background. Levanta ``AnalysisError`` com mensagem pronta."""
        if self._analyzer is None:
            raise AnalysisError(self.unavailable_reason or "Análise indisponível.")
        signals = self._analyzer.analyze(source, on_progress, check_cancelled)
        check_cancelled()
        return score_highlights(signals, params or HighlightParams())
