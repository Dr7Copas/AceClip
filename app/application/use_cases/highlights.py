"""Sugere destaques de uma mídia: mede os sinais (porta) e pontua (domínio)."""

from collections.abc import Callable
from fractions import Fraction

from app.application.ports.media_analysis import MediaAnalyzer
from app.domain.highlights import AnalysisError, Highlight, HighlightParams, score_highlights
from app.domain.media import MediaSource
from app.domain.project import AceClipProject
from app.domain.timeline import TrackKind


def locate_in_timeline(
    project: AceClipProject, media_id: str, seconds: Fraction
) -> tuple[str, int] | None:
    """Clipe (vídeo antes de áudio) e quadro da timeline onde ``seconds`` da mídia aparece."""
    rate = project.frame_rate
    clips = [c for c in project.timeline.clips() if c.media_id == media_id]
    clips.sort(key=lambda c: (c.kind is not TrackKind.VIDEO, c.start))
    for clip in clips:
        end = clip.source_in + clip.source_seconds(clip.duration, rate)
        if clip.source_in <= seconds < end:
            offset = (seconds - clip.source_in) / clip.speed
            return clip.clip_id, clip.start + int(offset * rate.as_fraction())
    return None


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
