"""Palavras com tempo viram frases; as palavras ficam em cada frase."""

import pytest

from app.domain.speech import GroupingParams, TranscriptSegment, TranscriptWord, group_words


def w(start, end, text):
    return TranscriptWord(start, end, text)


def test_sentences_break_at_final_punctuation_and_pauses():
    spoken = [w(0, 0.3, "Boa!"), w(0.4, 0.7, "Nossa,"), w(0.7, 1.0, "que"),
              w(1.0, 1.4, "jogada"), w(3.0, 3.4, "Vamos"), w(3.4, 3.8, "embora")]  # fmt: skip
    found = group_words(spoken)
    assert [(s.start, s.end, s.text) for s in found] == [
        (0, 0.3, "Boa!"), (0.4, 1.4, "Nossa, que jogada"), (3.0, 3.8, "Vamos embora")]  # fmt: skip
    assert [x.text for x in found[1].words] == ["Nossa,", "que", "jogada"]


def test_long_speech_is_split_by_time_and_word_count():
    many = [w(i * 0.5, i * 0.5 + 0.4, f"p{i}") for i in range(40)]
    found = group_words(many)
    assert all(s.end - s.start <= 8.0 and len(s.words) <= 24 for s in found)
    assert sum(len(s.words) for s in found) == 40
    short = group_words(many, GroupingParams(max_words=5))
    assert all(len(s.words) <= 5 for s in short)


def test_words_are_validated_and_must_fit_their_segment():
    assert group_words([]) == ()
    with pytest.raises(ValueError):
        TranscriptWord(2, 1, "x")
    with pytest.raises(ValueError):
        TranscriptWord(0, 1, " ")
    with pytest.raises(ValueError):
        TranscriptSegment(1, 2, "x", (w(0, 1, "x"),))
