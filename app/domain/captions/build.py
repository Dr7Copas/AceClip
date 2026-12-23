"""Legendas a partir da transcrição e edição do texto.

Frases da transcrição chegam a 8 s ou 24 palavras: grande demais para a tela, ainda mais na
vertical. Cada legenda tem no máximo ``max_chars`` (cerca de duas linhas curtas) e
``max_ms``, e termina numa pausa ou no fim de frase quando possível.
"""

import unicodedata
from dataclasses import dataclass, replace

from app.domain.captions.emphasis import carried
from app.domain.captions.model import Caption, CaptionWord, new_caption_id
from app.domain.speech import Transcript, TranscriptWord


@dataclass(frozen=True, slots=True)
class CaptionParams:
    max_chars: int = 32
    max_ms: int = 3500
    max_pause_ms: int = 700
    min_visible_ms: int = 300  # pedaço menor que isso não é mostrado


def captions_from_transcript(
    media_id: str,
    transcript: Transcript,
    ranges: list[tuple[float, float]],
    params: CaptionParams | None = None,
) -> tuple[Caption, ...]:
    """Legendas das palavras faladas dentro de ``ranges`` (segundos da gravação)."""
    params = params or CaptionParams()
    result: list[Caption] = []
    for segment in transcript.segments:
        words = segment.words or (TranscriptWord(segment.start, segment.end, segment.text),)
        inside = [w for w in words if _inside((w.start + w.end) / 2, ranges)]
        for group in _split(inside, params):
            result.append(_caption(media_id, group))
    return _no_overlap(result)


def edit_text(caption: Caption, text: str) -> Caption:
    """Novo texto. As palavras com tempo só ficam se continuarem as mesmas (ignorando
    maiúsculas e pontuação); senão a legenda fica com o tempo inteiro, sem palavras."""
    edited = replace(caption, text=text, words=(), emphasis=())
    if caption.emphasis:  # a marca segue a palavra
        kept = carried(caption.text, edited.text, caption.emphasis)
        edited = replace(edited, emphasis=kept)
    tokens = edited.text.split()
    same = len(tokens) == len(caption.words) and [_key(t) for t in tokens] == [
        _key(w.text) for w in caption.words
    ]
    if caption.words and same:
        words = tuple(replace(w, text=t) for w, t in zip(caption.words, tokens, strict=True))
        return replace(edited, words=words)
    return edited


def retime(caption: Caption, start_ms: int, end_ms: int) -> Caption:
    """Novos início e fim. Se alguma palavra ficar fora, a legenda perde o tempo por palavra
    (mostra o texto inteiro); as que cabem são cortadas ao novo intervalo."""
    words = tuple(
        replace(w, start_ms=max(w.start_ms, start_ms), end_ms=min(w.end_ms, end_ms))
        for w in caption.words
        if w.start_ms < end_ms and w.end_ms > start_ms
    )
    if len(words) != len(caption.words):
        words = ()
    return replace(caption, start_ms=start_ms, end_ms=end_ms, words=words)


def _split(words: list[TranscriptWord], params: CaptionParams) -> list[list[TranscriptWord]]:
    groups: list[list[TranscriptWord]] = []
    current: list[TranscriptWord] = []
    for word in words:
        if current:
            text = " ".join(w.text for w in [*current, word])
            if (
                len(text) > params.max_chars
                or (word.end - current[0].start) * 1000 > params.max_ms
                or (word.start - current[-1].end) * 1000 > params.max_pause_ms
            ):
                groups.append(current)
                current = []
        current.append(word)
    if current:
        groups.append(current)
    return groups


def _caption(media_id: str, words: list[TranscriptWord]) -> Caption:
    timed = []
    for word in words:
        start = round(word.start * 1000)
        timed.append(CaptionWord(start, max(start, round(word.end * 1000)), word.text))
    start, end = timed[0].start_ms, max(w.end_ms for w in timed)
    if end <= start:
        end = start + 1
    return Caption(new_caption_id(), media_id, start, end, " ".join(w.text for w in timed),
                   tuple(timed))  # fmt: skip


def _no_overlap(captions: list[Caption]) -> tuple[Caption, ...]:
    """Arredondamentos podem encostar uma legenda na anterior: corta o fim da anterior."""
    result: list[Caption] = []
    for caption in sorted(captions, key=lambda c: c.start_ms):
        if result and caption.start_ms < result[-1].end_ms:
            previous = result[-1]
            if caption.start_ms <= previous.start_ms:
                continue
            result[-1] = retime(previous, previous.start_ms, caption.start_ms)
        result.append(caption)
    return tuple(result)


def _inside(seconds: float, ranges: list[tuple[float, float]]) -> bool:
    return any(a <= seconds < b for a, b in ranges)


def _key(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text.lower())
    return "".join(c for c in decomposed if c.isalnum())
