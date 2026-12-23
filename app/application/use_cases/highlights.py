"""Sugere destaques de uma mídia: transcreve a fala (porta) e pontua as reações (domínio).

A pontuação por volume (``score_highlights``) foi reprovada nas lives do usuário, que usam
supressão de áudio; fica no domínio, sem uso no app, para gravações sem esse efeito.
"""

from collections.abc import Callable, Sequence
from fractions import Fraction
from math import floor

from app.application.ports.transcription import Transcriber
from app.domain.highlights import AnalysisError, Highlight, SpeechParams, score_speech
from app.domain.media import MediaSource
from app.domain.project import AceClipProject
from app.domain.speech import Transcript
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
            return clip.clip_id, floor(clip.frame_at(seconds, rate))
    return None


class HighlightFinder:
    """``resolve`` (opcional) monta o transcritor na hora: instalar ou remover o modelo
    muda a disponibilidade sem reiniciar o app."""

    def __init__(
        self,
        transcriber: Transcriber | None = None,
        unavailable_reason: str | None = None,
        *,
        resolve: Callable[[], Transcriber | None] | None = None,
    ):
        self._fixed = transcriber
        self._resolve = resolve
        self._reason = unavailable_reason or "Análise indisponível."

    @property
    def _transcriber(self) -> Transcriber | None:
        return self._resolve() if self._resolve is not None else self._fixed

    @property
    def needs_model(self) -> bool:
        """Indisponível só por falta do modelo (instalar resolve)."""
        return self._resolve is not None and not self.available

    @property
    def available(self) -> bool:
        return self._transcriber is not None

    @property
    def unavailable_reason(self) -> str | None:
        return None if self.available else self._reason

    def transcribe(
        self,
        source: MediaSource,
        on_progress: Callable[[float], None] = lambda fraction: None,
        check_cancelled: Callable[[], None] = lambda: None,
    ) -> Transcript:
        """A fala da mídia (em cache depois da primeira vez); também usada pelas legendas."""
        transcriber = self._transcriber
        if transcriber is None:
            raise AnalysisError(self._reason)
        return transcriber.transcribe(source, on_progress, check_cancelled)

    def align(
        self,
        source: MediaSource,
        transcript: Transcript,
        ranges: Sequence[tuple[float, float]],
        on_progress: Callable[[float], None] = lambda fraction: None,
        check_cancelled: Callable[[], None] = lambda: None,
    ) -> Transcript:
        """Tempos acertados nos trechos usados: só as legendas precisam dessa precisão."""
        transcriber = self._transcriber
        if transcriber is None:
            raise AnalysisError(self._reason)
        return transcriber.align(source, transcript, ranges, on_progress, check_cancelled)

    def find(
        self,
        source: MediaSource,
        params: SpeechParams | None = None,
        on_progress: Callable[[float], None] = lambda fraction: None,
        check_cancelled: Callable[[], None] = lambda: None,
    ) -> tuple[Highlight, ...]:
        """Roda em background. Levanta ``AnalysisError`` com mensagem pronta."""
        transcript = self.transcribe(source, on_progress, check_cancelled)
        check_cancelled()
        return score_speech(transcript, float(source.info.duration), params or SpeechParams())
