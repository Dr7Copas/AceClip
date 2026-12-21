"""Porta da análise musical (implementada por ``FFmpegMusicAnalyzer``)."""

from collections.abc import Callable
from typing import Protocol

from app.domain.media import MediaSource
from app.domain.music import MusicMap


class MusicAnalyzer(Protocol):
    def analyze(
        self,
        source: MediaSource,
        on_progress: Callable[[float], None] = ...,
        check_cancelled: Callable[[], None] | None = None,
    ) -> MusicMap:
        """Mapa da música da primeira faixa de áudio (em cache). ``on_progress`` recebe 0–1.

        Levanta ``MusicAnalysisError`` com mensagem pronta. Bloqueia: chamar em background."""
        ...

    def cached(self, source: MediaSource) -> MusicMap | None:
        """Só o mapa já guardado em cache, sem analisar (rápido). None sem mapa."""
        ...
