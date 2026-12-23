"""Lê as palavras que o filtro ``whisper`` grava (``max_len=1``) e limpa o que o modelo inventa.

Medido nas lives de teste: em música, ruído e silêncio o modelo repete frases curtas ("e aí"
a cada 2 s) e inventa encerramentos de vídeo. O início de uma palavra depois de uma pausa vem
adiantado (até ~1,5 s); o fim é confiável, então o início é limitado pelo tamanho da palavra.
"""

import json
import logging
import re
import unicodedata

from app.domain.speech import TranscriptSegment, TranscriptWord

_LINE = re.compile(r'^\{"start":(\d+),"end":(\d+),"text":"(.*)","language":"[^"]*"\}\s*$')
# Frases que o Whisper inventa em música, ruído ou silêncio (medido nas lives de teste).
# Também repetidas ("e aí e aí e aí"), como o modelo faz em música e silêncio.
HALLUCINATIONS = re.compile(
    r"^((e a[ií]|obrigad[oa]|tchau|m[uú]sica|legendas? pela comunidade.*|inscreva-se.*)\W*)+$"
    r"|^\W*$",
    re.IGNORECASE,
)
# A mesma sequência curta 5+ vezes seguidas é laço do modelo. Com 3 ("vai, vai, vai") é
# reação de verdade: medido na live, cortar a partir de 3 tirava destaques marcados.
MIN_REPEATS = 5
_SECONDS_PER_LETTER = 0.09
_MAX_WORD_SECONDS = 1.2

_logger = logging.getLogger(__name__)


def parse_word_lines(lines: list[str]) -> list[tuple[int, int, str]]:
    """(início ms, fim ms, texto) de cada linha. Versões antigas do filtro não escapavam
    aspas no texto: há recuperação."""
    result = []
    for line in lines:
        if not line.strip():
            continue
        try:
            data = json.loads(line)
            start, end, text = int(data["start"]), int(data["end"]), str(data["text"])
        except (ValueError, KeyError, TypeError):
            match = _LINE.match(line)
            if match is None:
                _logger.warning("Linha da transcrição ignorada (%d caracteres)", len(line))
                continue
            start, end, text = int(match[1]), int(match[2]), match[3].replace('\\"', '"')
        result.append((start, end, text))
    return result


def merge_punctuation(words: list[TranscriptWord]) -> list[TranscriptWord]:
    """Pontuação solta (",", "?") vai para a palavra anterior."""
    result: list[TranscriptWord] = []
    for word in words:
        if not word_key(word.text):
            if result:
                last = result[-1]
                result[-1] = TranscriptWord(last.start, max(last.end, word.end),
                                            last.text + word.text.strip())  # fmt: skip
            continue
        result.append(word)
    return result


def drop_repeats(words: list[TranscriptWord]) -> list[TranscriptWord]:
    """Mantém só a primeira vez de uma sequência de 1 a 4 palavras repetida 5+ vezes seguidas."""
    keys = [word_key(w.text) for w in words]
    keep: list[int] = []
    index = 0
    while index < len(words):
        skipped = False
        for size in range(1, 5):
            unit = keys[index : index + size]
            if len(unit) < size:
                break
            repeats = 1
            while keys[index + repeats * size : index + (repeats + 1) * size] == unit:
                repeats += 1
            if repeats >= MIN_REPEATS:
                keep.extend(range(index, index + size))
                index += repeats * size
                skipped = True
                break
        if not skipped:
            keep.append(index)
            index += 1
    return [words[i] for i in keep]


def longest_word(text: str) -> float:
    """Segundos que uma palavra com essas letras pode durar."""
    return min(_MAX_WORD_SECONDS, 0.2 + _SECONDS_PER_LETTER * len(word_key(text)))


def tighten_start(word: TranscriptWord) -> TranscriptWord:
    """Limita a duração pela quantidade de letras, medindo a partir do fim."""
    start = max(word.start, word.end - longest_word(word.text))
    return word if start == word.start else TranscriptWord(start, word.end, word.text)


def without_hallucinations(
    segments: tuple[TranscriptSegment, ...],
) -> tuple[TranscriptSegment, ...]:
    return tuple(s for s in segments if not HALLUCINATIONS.match(s.text.strip()))


def word_key(text: str) -> str:
    decomposed = unicodedata.normalize("NFD", text.lower())
    return "".join(c for c in decomposed if c.isalnum())
