"""Porta de transcrição da fala (implementada por ``FFmpegTranscriber``)."""

from collections.abc import Callable, Sequence
from typing import Protocol

from app.domain.media import MediaSource
from app.domain.speech import Transcript


class Transcriber(Protocol):
    def transcribe(
        self,
        source: MediaSource,
        on_progress: Callable[[float], None] = ...,
        check_cancelled: Callable[[], None] | None = None,
    ) -> Transcript:
        """Fala com tempos (em cache). ``on_progress`` recebe 0–1.

        Levanta ``AnalysisError`` com mensagem pronta. Bloqueia: chamar em background."""
        ...

    def align(
        self,
        source: MediaSource,
        transcript: Transcript,
        ranges: Sequence[tuple[float, float]],
        on_progress: Callable[[float], None] = ...,
        check_cancelled: Callable[[], None] | None = None,
    ) -> Transcript:
        """A mesma fala com o tempo acertado nos trechos duvidosos dentro de ``ranges``."""
        ...
