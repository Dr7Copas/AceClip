"""Destaques pela fala: onde aparecem reações ("boa!", "nossa", "não acredito", palavrões).

Medido com lives reais: o volume não serve quando o streamer usa supressão (o jogo e os
amigos abaixam quando ele fala), mas as reações ditas em voz alta acompanham comemorações,
sustos e risadas. Cada palavra vale mais quanto mais rara for na própria gravação: quem
fala "cara" a cada frase não transforma toda conversa em destaque.
"""

import math
import re
import unicodedata
from collections import Counter
from dataclasses import dataclass
from fractions import Fraction

from app.domain.highlights.scoring import Highlight
from app.domain.speech import Transcript, TranscriptSegment

# Português do Brasil, sem acentos e em minúsculas. Expressões com espaço valem inteiras.
REACTIONS_PT = (
    "boa",
    "nossa",
    "caramba",
    "caraca",
    "caralho",
    "porra",
    "puta",
    "merda",
    "droga",
    "cacete",
    "peguei",
    "consegui",
    "conseguimos",
    "ganhamos",
    "ganhei",
    "eita",
    "vamo",
    "vamos",
    "bora",
    "meu deus",
    "nao acredito",
    "que isso",
    "socorro",
    "uau",
    "rapaz",
    "miseravel",
    "morri",
    "morreu",
    "mentira",
    "serio",
    "olha isso",
    "toma",
    "isso",
)
_LAUGH = r"k{3,}|(?:ha){2,}|(?:he){2,}|(?:rs){2,}"
_PATTERN = re.compile(
    r"\b(" + "|".join(sorted((re.escape(w) for w in REACTIONS_PT), key=len, reverse=True))
    + "|" + _LAUGH + r")\b"
)  # fmt: skip


@dataclass(frozen=True, slots=True)
class SpeechParams:
    window: int = 15  # segundos avaliados juntos
    step: int = 5
    min_gap: int = 30  # segundos entre sugestões
    pre_roll: int = 6  # contexto antes da primeira reação
    post_roll: int = 4  # depois do fim da última
    max_results: int = 40  # candidatos para revisar, não certezas


def normalize(text: str) -> str:
    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return plain.lower()


def reactions_in(text: str) -> list[str]:
    words = _PATTERN.findall(normalize(text))
    return ["risada" if re.fullmatch(_LAUGH, word) else word for word in words]


def score_speech(
    transcript: Transcript, duration: float, params: SpeechParams = SpeechParams()
) -> tuple[Highlight, ...]:
    """Melhores janelas de reações, da maior nota para a menor (empate: a mais cedo)."""
    # um trecho que começa no fim da mídia (tempos medidos) não tem onde aparecer
    segments = tuple(s for s in transcript.segments if s.start < duration)
    found = [reactions_in(segment.text) for segment in segments]
    weights = _rarity(found, len(segments))
    seconds = max(1, math.ceil(duration))
    per_second = [0.0] * seconds
    for segment, words in zip(segments, found, strict=True):
        second = min(seconds - 1, int(segment.start))
        per_second[second] += sum(weights[word] for word in words)
    windows = [
        (start, sum(per_second[start : start + params.window]))
        for start in range(0, max(1, seconds - params.window + 1), params.step)
    ]
    windows = [w for w in windows if w[1] > 0]
    windows.sort(key=lambda w: (-w[1], w[0]))
    chosen: list[tuple[int, float]] = []
    for start, value in windows:
        if len(chosen) >= params.max_results:
            break
        if all(abs(start - other) >= params.min_gap for other, _ in chosen):
            chosen.append((start, value))
    top = chosen[0][1] if chosen else 1.0
    result = [
        _highlight(start, value, top, segments, found, weights, duration, params)
        for start, value in chosen
    ]
    return tuple(result)


def _rarity(found: list[list[str]], total: int) -> dict[str, float]:
    """Peso por palavra: log(trechos / trechos em que aparece), nunca abaixo de 0,5."""
    presence = Counter(word for words in found for word in set(words))
    return {word: max(0.5, math.log((total + 1) / (count + 1))) for word, count in presence.items()}


def _highlight(
    start: int,
    value: float,
    top: float,
    segments: tuple[TranscriptSegment, ...],
    found: list[list[str]],
    weights: dict[str, float],
    duration: float,
    params: SpeechParams,
) -> Highlight:
    end = start + params.window
    inside = [
        (segment, words)
        for segment, words in zip(segments, found, strict=True)
        if start <= segment.start < end
    ]
    reacting = [segment for segment, words in inside if words]
    begin = max(0.0, reacting[0].start - params.pre_roll)
    finish = min(duration, max(s.end for s in reacting) + params.post_roll)
    for segment in segments:  # não cortar uma frase no meio
        if segment.start < begin < segment.end:
            begin = segment.start
        if segment.start < finish < segment.end:
            finish = min(duration, segment.end)
    best_segment, _words = max(
        inside, key=lambda item: (sum(weights[w] for w in item[1]), -item[0].start)
    )
    words = sorted({w for _, ws in inside for w in ws}, key=lambda w: (-weights[w], w))
    reasons = ["Reações: " + ", ".join(f"“{w}”" for w in words[:4])]
    return Highlight(
        start=_tenths(begin),
        end=_tenths(finish),
        peak=_tenths(best_segment.start),
        score=40 + round(60 * value / top),
        reasons=tuple(reasons),
        quote=best_segment.text.strip(),
    )


def _tenths(value: float) -> Fraction:
    return Fraction(round(value * 10), 10)
