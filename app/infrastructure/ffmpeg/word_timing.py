"""Acerta o tempo das palavras quando a fala vem depois de música ou som de jogo.

Medido em 2026-12-23: num trecho que começa com som sem fala, o Whisper marca a primeira frase
desde o começo do trecho e estica as palavras (a 1ª saiu 3,5 s adiantada com 4 s de som antes
da voz, e 10 s com 12 s). O texto está certo; só o tempo não. O sinal é uma palavra longa
demais para as letras que tem.

Aqui o mesmo trecho é ouvido de novo começando cada vez mais tarde. Enquanto a palavra ainda
está no som, ela é reconhecida, e quanto mais perto dela o som começa, menor o erro: vale o
tempo da última vez em que ela apareceu, antes de sumir. Depois disso o modelo às vezes inventa
a mesma frase sobre o jogo (medido numa live), e essas vezes não contam.
"""

import difflib
import itertools
from collections.abc import Iterable

from app.domain.speech import Transcript, TranscriptSegment, TranscriptWord, group_words
from app.infrastructure.ffmpeg.speech_chunks import SAMPLE_RATE, WINDOW, Chunk
from app.infrastructure.ffmpeg.whisper_words import (
    longest_word,
    merge_punctuation,
    tighten_start,
    word_key,
)

STEP = 1.0  # segundos entre um começo e o seguinte
_STRETCHED = 1.0  # segundos além do tamanho normal da palavra
_GONE = 3  # escutas seguidas sem a palavra: a fala já ficou para trás
_MIN_LETTERS = 4  # coincidência de uma palavra só, menor que isso, não conta

Word = tuple[int, int, str]


def stretched_chunks(raw: list[Word], group: list[Chunk]) -> list[tuple[float, float]]:
    """Trechos com alguma palavra longa demais (tempos do modelo, em ms, na sequência)."""
    found = set()
    for start_ms, end_ms, text in raw:
        index = start_ms // (WINDOW * 1000)
        if index >= len(group) or not word_key(text):
            continue
        start = start_ms / 1000 - index * WINDOW
        end = min(end_ms / 1000 - index * WINDOW, group[index].length)
        if end - start > longest_word(text) + _STRETCHED:
            found.add(index)
    return [(group[i].start, group[i].end) for i in sorted(found)]


def offsets(length: float) -> list[float]:
    """Onde cada nova escuta começa, dentro do trecho (a primeira é o trecho inteiro)."""
    count = max(1, int((length - 1.0) // STEP) + 1)
    return [index * STEP for index in range(count)]


def later_starts_graph(inputs: list[str], spans: list[tuple[float, float]], whisper: str) -> str:
    """Uma entrada por trecho; cada escuta é completada até 30 s, em sequência."""
    parts, labels = [], []
    for number, (mixed, (start, end)) in enumerate(zip(inputs, spans, strict=True)):
        begins = offsets(end - start)
        copies = [f"[s{number}x{i}]" for i in range(len(begins))]
        parts.append(
            f"{mixed}aresample={SAMPLE_RATE},aformat=sample_fmts=flt:channel_layouts=mono,"
            f"asplit={len(begins)}{''.join(copies)}"
        )
        for i, begin in enumerate(begins):
            label = f"[w{number}x{i}]"
            parts.append(
                f"{copies[i]}atrim=start={begin:.3f},asetpts=PTS-STARTPTS,"
                f"apad=whole_len={WINDOW * SAMPLE_RATE}{label}"
            )
            labels.append(label)
    parts.append(
        f"{''.join(labels)}concat=n={len(labels)}:v=0:a=1,"
        f"asetnsamples=n={SAMPLE_RATE // 10}:p=0,{whisper}"
    )
    return ";".join(parts)


def heard(raw: list[Word], spans: list[tuple[float, float]]) -> list[list[list[TranscriptWord]]]:
    """Por trecho, as palavras de cada escuta (da que começa antes à que começa depois), em
    segundos da gravação."""
    places = [(n, begin) for n, (a, b) in enumerate(spans) for begin in offsets(b - a)]
    runs: list[list[TranscriptWord]] = [[] for _ in places]
    for start_ms, end_ms, text in raw:
        index = start_ms // (WINDOW * 1000)
        if index >= len(places) or not text.strip():
            continue
        number, begin = places[index]
        first, last = spans[number]
        start = first + begin + start_ms / 1000 - index * WINDOW
        end = first + begin + end_ms / 1000 - index * WINDOW
        if start < last:  # depois disso é o silêncio de enchimento
            runs[index].append(TranscriptWord(start, max(start, min(end, last)), text.strip()))
    result: list[list[list[TranscriptWord]]] = [[] for _ in spans]
    for (number, _begin), run in zip(places, runs, strict=True):
        result[number].append(merge_punctuation(run))
    return result


def retimed(
    words: list[TranscriptWord], runs: Iterable[list[TranscriptWord]]
) -> list[TranscriptWord]:
    """``words`` com o tempo da última escuta em que cada uma apareceu; texto e ordem iguais."""
    keys = [word_key(w.text) for w in words]
    best = list(words)
    last_heard = [0] * len(words)
    for number, run in enumerate(runs):
        matcher = difflib.SequenceMatcher(None, keys, [word_key(w.text) for w in run], False)
        for block in matcher.get_matching_blocks():
            if block.size < 2 and len("".join(keys[block.a : block.a + block.size])) < _MIN_LETTERS:
                continue
            for step in range(block.size):
                place = block.a + step
                if number - last_heard[place] <= _GONE:
                    best[place], last_heard[place] = run[block.b + step], number
    result: list[TranscriptWord] = []
    for word, found in zip(words, best, strict=True):
        found = tighten_start(TranscriptWord(found.start, found.end, word.text))
        if result and found.start < result[-1].start:  # escutas diferentes podem se cruzar
            start = result[-1].start
            found = TranscriptWord(start, max(start, found.end), word.text)
        result.append(found)
    return result


def words_between(transcript: Transcript, start: float, end: float) -> list[TranscriptWord]:
    return [w for s in transcript.segments for w in s.words if start <= w.start < end]


def with_times(
    transcript: Transcript, changed: dict[tuple[float, float], list[TranscriptWord]]
) -> Transcript:
    """Troca as palavras dos trechos e refaz só as frases que passam por eles."""
    kept: list[TranscriptSegment] = []
    loose: list[TranscriptWord] = []
    for segment in transcript.segments:
        if any(a <= w.start < b for w in segment.words for a, b in changed):
            loose += [w for w in segment.words if not any(a <= w.start < b for a, b in changed)]
        else:
            kept.append(segment)
    for words in changed.values():
        loose += words
    kept += group_words(_apart(sorted(loose, key=lambda w: w.start)))
    kept.sort(key=lambda s: s.start)
    doubtful = tuple(span for span in transcript.doubtful if span not in changed)
    return Transcript(transcript.language, tuple(kept), doubtful)


def _apart(words: list[TranscriptWord]) -> list[TranscriptWord]:
    """Uma palavra termina, no máximo, quando a seguinte começa."""
    return [
        TranscriptWord(w.start, min(w.end, following.start), w.text)
        for w, following in itertools.pairwise(words)
    ] + words[-1:]
