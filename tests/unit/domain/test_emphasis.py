"""Palavras de destaque: a sugestão, a marca que segue a palavra e a validação."""

from dataclasses import replace

import pytest

from app.domain.captions import (
    Caption,
    CaptionStyle,
    CaptionWord,
    EmphasisReason,
    edit_text,
    retime,
    suggest_emphasis,
)
from app.domain.errors import DomainValidationError

ID, MEDIA = "aaaa0000-0000-4000-8000-000000000001", "aaaa0000-0000-4000-8000-000000000002"


def caption(text, emphasis=()):
    tokens = text.split()
    words = tuple(CaptionWord(i * 300, i * 300 + 300, t) for i, t in enumerate(tokens))
    return Caption(ID, MEDIA, 0, 300 * len(tokens), text, words, emphasis)


@pytest.mark.parametrize(
    ("text", "word", "reason"),
    [
        ("fiz 30 abates hoje", "30", EmphasisReason.NUMBER),
        ("isso é impossível cara", "impossível", EmphasisReason.STRONG),
        ("olha essa jogada!", "jogada", EmphasisReason.SHOUT),
        ("ganhei! nunca mais jogo", "ganhei", EmphasisReason.STRONG),  # dois motivos vencem um
    ],
)
def test_one_word_with_its_reason(text, word, reason):
    found = suggest_emphasis(caption(text))
    assert (found.word, found.reason) == (word, reason)


def test_common_words_and_plain_lines_have_no_suggestion():
    assert suggest_emphasis(caption("eu vou para a base agora")) is None
    assert suggest_emphasis(caption("não!")) is None
    assert suggest_emphasis(caption("vamos pegar aquele item")) is None


def test_louder_word_counts_only_with_every_word_measured():
    line = caption("vamos pegar aquele item")
    assert suggest_emphasis(line, [-20, -12, -20, -20]).reason is EmphasisReason.LOUD
    assert suggest_emphasis(line, [-20, -18, -20, -20]) is None
    assert suggest_emphasis(line, [-20, -12]) is None


def test_the_mark_follows_the_word_when_the_text_changes():
    line = caption("que jogada linda", (1,))
    assert edit_text(line, "Que jogada, linda").emphasis == (1,)
    assert edit_text(line, "mas que jogada linda").emphasis == (2,)
    changed = edit_text(line, "que lance lindo")
    assert changed.emphasis == () and changed.words == ()
    assert retime(line, 0, 500).emphasis == (1,)


def test_positions_are_checked_and_ordered():
    assert caption("a b c", (2, 0, 2)).emphasis == (0, 2)
    for bad in ((3,), (-1,), (True,), ("1",)):
        with pytest.raises(DomainValidationError):
            caption("a b c", bad)
    with pytest.raises(DomainValidationError):
        replace(CaptionStyle(), emphasis=None)
