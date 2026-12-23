"""Gera legendas da fala para os trechos das gravações que estão na timeline.

Usa a mesma transcrição dos destaques (em cache): numa gravação já analisada sai na hora; numa
nova, transcreve o arquivo inteiro antes (minutos na placa de vídeo, mais de uma hora sem ela).
Só os trechos usados pelos clipes viram legendas, para o projeto não guardar a conversa toda.
"""

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Protocol

from app.domain.captions import (
    Caption,
    CaptionParams,
    PlacedCaption,
    captions_from_transcript,
    captions_on_timeline,
)
from app.domain.highlights import AnalysisError
from app.domain.media import MediaSource
from app.domain.project import AceClipProject
from app.domain.speech import Transcript


class SpeechSource(Protocol):
    @property
    def available(self) -> bool: ...

    @property
    def unavailable_reason(self) -> str | None: ...

    @property
    def needs_model(self) -> bool: ...

    def transcribe(
        self,
        source: MediaSource,
        on_progress: Callable[[float], None] = ...,
        check_cancelled: Callable[[], None] = ...,
    ) -> Transcript: ...

    def align(
        self,
        source: MediaSource,
        transcript: Transcript,
        ranges: Sequence[tuple[float, float]],
        on_progress: Callable[[float], None] = ...,
        check_cancelled: Callable[[], None] = ...,
    ) -> Transcript: ...


ALIGN_SHARE = 0.2  # parte da barra para acertar o tempo das palavras


@dataclass(frozen=True)
class CaptionRequest:
    source: MediaSource
    ranges: tuple[tuple[float, float], ...]  # segundos da gravação usados na timeline


def caption_requests(project: AceClipProject) -> tuple[CaptionRequest, ...]:
    """Gravações com áudio usadas na timeline e os trechos (unidos) que cada uma ocupa."""
    spans: dict[str, list[tuple[float, float]]] = {}
    for clip in project.timeline.clips():
        start = clip.source_in
        end = start + clip.source_seconds(clip.duration, project.frame_rate)
        spans.setdefault(clip.media_id, []).append((float(start), float(end)))
    requests = []
    for source in project.media:
        if source.media_id in spans and source.info.audio:
            requests.append(CaptionRequest(source, _merged(spans[source.media_id])))
    return tuple(requests)


class CaptionGenerator:
    def __init__(self, speech: SpeechSource, params: CaptionParams | None = None) -> None:
        self._speech = speech
        self._params = params or CaptionParams()

    @property
    def available(self) -> bool:
        return self._speech.available

    @property
    def unavailable_reason(self) -> str | None:
        reason = self._speech.unavailable_reason
        return (
            None
            if reason is None
            else reason.replace("Destaques desabilitados", "Legendas da fala indisponíveis")
        )

    @property
    def needs_model(self) -> bool:
        return self._speech.needs_model

    def generate(
        self,
        requests: tuple[CaptionRequest, ...],
        on_progress: Callable[[float], None] = lambda fraction: None,
        check_cancelled: Callable[[], None] = lambda: None,
    ) -> tuple[Caption, ...]:
        """Roda em background. Levanta ``AnalysisError`` com mensagem pronta."""
        if not requests:
            raise AnalysisError("Coloque na timeline uma gravação com fala antes de gerar.")
        total = sum(float(r.source.info.duration) for r in requests) or 1.0
        done = 0.0
        captions: list[Caption] = []
        for request in requests:
            length = float(request.source.info.duration)

            def report(fraction: float, done: float = done, length: float = length) -> None:
                on_progress(min(1.0, (done + fraction * length) / total))

            def transcribing(fraction: float, report=report) -> None:
                report(fraction * (1 - ALIGN_SHARE))

            def aligning(fraction: float, report=report) -> None:
                report(1 - ALIGN_SHARE + fraction * ALIGN_SHARE)

            transcript = self._speech.transcribe(request.source, transcribing, check_cancelled)
            check_cancelled()
            if transcript.doubtful:
                transcript = self._speech.align(
                    request.source, transcript, request.ranges, aligning, check_cancelled
                )
                check_cancelled()
            captions += captions_from_transcript(
                request.source.media_id, transcript, list(request.ranges), self._params
            )
            done += length
        on_progress(1.0)
        return tuple(captions)


def _merged(spans: list[tuple[float, float]]) -> tuple[tuple[float, float], ...]:
    result: list[tuple[float, float]] = []
    for start, end in sorted(spans):
        if result and start <= result[-1][1]:
            result[-1] = (result[-1][0], max(result[-1][1], end))
        else:
            result.append((start, end))
    return tuple(result)


_placed_cache: list = [None, None, None, ()]  # timeline, legendas, taxa, resultado


def placed_captions(project: AceClipProject) -> tuple[PlacedCaption, ...]:
    """``captions_on_timeline`` do projeto, guardado para o último estado: a aba, o preview
    e o quadro exato pedem o mesmo resultado a cada passo do cursor, e numa live inteira
    ele custa dezenas de milissegundos. Timeline e legendas são trocadas a cada edição
    (nunca alteradas), então a identidade basta como chave."""
    timeline, captions, rate, placed = _placed_cache
    if timeline is project.timeline and captions is project.captions and rate is project.frame_rate:
        return placed
    placed = tuple(captions_on_timeline(project.timeline, project.captions, project.frame_rate))
    _placed_cache[:] = [project.timeline, project.captions, project.frame_rate, placed]
    return placed
