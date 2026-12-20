"""Agrupa palavras com tempo em frases (trechos de fala).

Quebra em pontuação final, em pausas e num tamanho máximo, para destaques citarem frases e
legendas não virarem parágrafos. As palavras ficam guardadas em cada trecho.
"""

from dataclasses import dataclass

from app.domain.speech.transcript import TranscriptSegment, TranscriptWord

_FINAL = (".", "?", "!", "…")


@dataclass(frozen=True, slots=True)
class GroupingParams:
    max_pause: float = 1.5  # segundos sem fala que encerram a frase
    max_seconds: float = 8.0
    max_words: int = 24


def group_words(
    words: list[TranscriptWord] | tuple[TranscriptWord, ...],
    params: GroupingParams | None = None,
) -> tuple[TranscriptSegment, ...]:
    """``words`` em ordem de tempo. Devolve trechos com o texto unido por espaços."""
    params = params or GroupingParams()
    segments: list[TranscriptSegment] = []
    current: list[TranscriptWord] = []

    def close() -> None:
        if current:
            text = " ".join(w.text.strip() for w in current)
            segments.append(
                TranscriptSegment(current[0].start, current[-1].end, text, tuple(current))
            )
            current.clear()

    for word in words:
        if current and (
            word.start - current[-1].end > params.max_pause
            or word.end - current[0].start > params.max_seconds
            or len(current) >= params.max_words
        ):
            close()
        current.append(word)
        if word.text.rstrip().endswith(_FINAL):
            close()
    close()
    return tuple(segments)
