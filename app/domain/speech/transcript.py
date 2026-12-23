"""Transcrição: trechos de fala com início e fim em segundos da mídia.

Tempos são medições do reconhecedor (``float``); quem edita converte para quadros.
"""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class TranscriptWord:
    """Uma palavra com seus tempos (base das legendas palavra a palavra)."""

    start: float
    end: float
    text: str

    def __post_init__(self) -> None:
        if self.start < 0 or self.end < self.start:
            raise ValueError("palavra com tempos inválidos")
        if not self.text.strip():
            raise ValueError("palavra vazia")


@dataclass(frozen=True, slots=True)
class TranscriptSegment:
    start: float
    end: float
    text: str
    words: tuple[TranscriptWord, ...] = ()  # vazio em transcrições sem tempo por palavra

    def __post_init__(self) -> None:
        if self.start < 0 or self.end < self.start:
            raise ValueError("trecho de fala com tempos inválidos")
        if any(w.start < self.start - 1e-6 or w.end > self.end + 1e-6 for w in self.words):
            raise ValueError("palavra fora do trecho de fala")


@dataclass(frozen=True, slots=True)
class Transcript:
    language: str
    segments: tuple[TranscriptSegment, ...]
    # trechos (início, fim) em que as palavras podem estar adiantadas
    doubtful: tuple[tuple[float, float], ...] = ()

    def __post_init__(self) -> None:
        if any(b.start < a.start for a, b in zip(self.segments, self.segments[1:], strict=False)):
            raise ValueError("trechos de fala fora de ordem")

    def segment_at(self, seconds: float) -> TranscriptSegment | None:
        """Trecho que está sendo falado em ``seconds`` (o último que começou antes)."""
        found = None
        for segment in self.segments:
            if segment.start > seconds:
                break
            if segment.end >= seconds:
                found = segment
        return found
