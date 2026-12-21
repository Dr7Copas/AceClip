"""Trechos ruins das gravações (escuros e parados), pela porta. Só roda quando o usuário
pede (opção da montagem): nada é analisado ao importar."""

from collections.abc import Callable

from app.application.ports.footage_analysis import FootageAnalyzer
from app.domain.footage import FootageAnalysisError, FootageMap
from app.domain.media import MediaSource


class FootageAnalysis:
    def __init__(self, analyzer: FootageAnalyzer | None, unavailable_reason: str | None = None):
        self._analyzer = analyzer
        self._reason = unavailable_reason or "Leitura dos trechos indisponível."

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
    ) -> FootageMap:
        """Roda em background (~2 a 4 min por hora de vídeo; em cache depois). Levanta
        ``FootageAnalysisError`` com mensagem pronta."""
        if self._analyzer is None:
            raise FootageAnalysisError(self._reason)
        return self._analyzer.analyze(source, on_progress, check_cancelled)

    def cached(self, source: MediaSource) -> FootageMap | None:
        return None if self._analyzer is None else self._analyzer.cached(source)
