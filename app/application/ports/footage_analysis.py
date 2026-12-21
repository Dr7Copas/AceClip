"""Porta da leitura dos trechos ruins de uma gravação (``FFmpegFootageAnalyzer``)."""

from collections.abc import Callable
from typing import Protocol

from app.domain.footage import FootageMap
from app.domain.media import MediaSource


class FootageAnalyzer(Protocol):
    def analyze(
        self,
        source: MediaSource,
        on_progress: Callable[[float], None] = ...,
        check_cancelled: Callable[[], None] | None = None,
    ) -> FootageMap:
        """Trechos escuros e parados da primeira faixa de vídeo (em cache). ``on_progress``
        recebe 0–1. Levanta ``FootageAnalysisError`` com mensagem pronta. Bloqueia."""
        ...

    def cached(self, source: MediaSource) -> FootageMap | None:
        """Só o mapa já guardado em cache, sem analisar (rápido). None sem mapa."""
        ...
