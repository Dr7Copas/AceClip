"""Limpeza das palavras do Whisper: pontuação, repetições, início adiantado, frases inventadas."""

from app.domain.speech import TranscriptSegment, TranscriptWord
from app.infrastructure.ffmpeg.whisper_words import (
    drop_repeats,
    merge_punctuation,
    parse_word_lines,
    tighten_start,
    without_hallucinations,
)


def words(*texts):
    return [TranscriptWord(i, i + 0.5, t) for i, t in enumerate(texts)]


def test_parser_reads_escaped_and_unescaped_quotes_and_skips_garbage():
    lines = [
        '{"start":0,"end":500,"text":" \\"boa\\"","language":"pt"}',
        '{"start":600,"end":900,"text":" ele disse "isso"","language":"pt"}',  # versão antiga
        "{quebrado",
        "",
    ]
    assert parse_word_lines(lines) == [(0, 500, ' "boa"'), (600, 900, ' ele disse "isso"')]


def test_loose_punctuation_joins_the_previous_word():
    merged = merge_punctuation(words("?", "Boa", "!", "Nossa", ","))
    assert [w.text for w in merged] == ["Boa!", "Nossa,"]
    assert merged[0].end == 2.5


def test_loops_keep_only_the_first_time():
    loop = ("e", "aí", "e", "aí", "E", "aí,", "e", "aí", "e", "aí")
    found = drop_repeats(words(*loop, "vamos", "nessa", "nessa"))
    assert [w.text for w in found] == ["e", "aí", "vamos", "nessa", "nessa"]
    assert [w.text for w in drop_repeats(words(*["boa"] * 6))] == ["boa"]
    reaction = words("boa", "boa", "boa", "boa")  # reação de verdade: fica inteira
    assert drop_repeats(reaction) == reaction


def test_start_after_a_pause_is_limited_by_the_word_size():
    late = tighten_start(TranscriptWord(10.0, 15.0, "Boa!"))
    assert late.start == 15.0 - (0.2 + 0.09 * 3) and late.end == 15.0
    long_word = tighten_start(TranscriptWord(0.0, 5.0, "inacreditavelmente"))
    assert long_word.start == 5.0 - 1.2
    normal = TranscriptWord(1.0, 1.3, "que")
    assert tighten_start(normal) is normal


def test_invented_sentences_are_dropped():
    segments = (TranscriptSegment(0, 1, "E aí"), TranscriptSegment(1, 2, "Música."),
                TranscriptSegment(2, 3, "E aí, beleza?"),
                TranscriptSegment(3, 4, "e aí e aí, e aí"),
                TranscriptSegment(4, 5, "..."))  # fmt: skip
    assert [s.text for s in without_hallucinations(segments)] == ["E aí, beleza?"]
