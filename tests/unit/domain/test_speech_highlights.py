"""Destaques pela fala, com frases inventadas (nunca falas reais de gravações)."""

from fractions import Fraction

import pytest

from app.domain.highlights import SpeechParams, reactions_in, score_speech
from app.domain.speech import Transcript, TranscriptSegment


def transcript(*items):
    return Transcript("pt", tuple(TranscriptSegment(s, e, t) for s, e, t in items))


def chat(duration=600, every=6):
    """Conversa comum: uma frase sem reação a cada ``every`` segundos."""
    return [(t, t + 3, "A gente vai pro norte depois da ponte.") for t in range(0, duration, every)]


def test_reactions_ignore_case_and_accents_and_find_laughter():
    assert reactions_in("NÃO ACREDITO, que isso! kkkkk") == ["nao acredito", "que isso", "risada"]
    assert reactions_in("Hahaha, boa!") == ["risada", "boa"]
    assert reactions_in("A boate e o isso­pro") == []  # só palavras inteiras
    assert reactions_in("kk") == []


def test_reaction_window_wins_over_plain_conversation():
    items = sorted([*chat(), (301, 303, "Boa! Nossa, peguei ele!")])
    (best,) = score_speech(transcript(*items), 600, SpeechParams(max_results=1))
    assert best.peak == Fraction(301)
    assert best.score == 100 and best.quote == "Boa! Nossa, peguei ele!"
    assert best.reasons == ("Reações: “boa”, “nossa”, “peguei”",)


def test_common_words_weigh_less_than_rare_ones():
    items = [(t, t + 2, "Vamos, vamos.") for t in range(0, 600, 10)]  # bordão
    items += [(400, 402, "Meu Deus!")]
    found = score_speech(transcript(*sorted(items)), 600)
    assert found[0].peak == Fraction(400)


def test_suggestions_are_spaced_and_limited():
    items = [(t, t + 1, "Boa!") for t in (100, 110, 300, 500)]
    found = score_speech(transcript(*items), 600, SpeechParams(min_gap=30))
    starts = sorted(float(h.peak) for h in found)
    assert starts == [100.0, 300.0, 500.0]  # 110 fica na mesma janela de 100
    assert len(score_speech(transcript(*items), 600, SpeechParams(max_results=2))) == 2
    assert score_speech(transcript(*items), 600, SpeechParams(max_results=0)) == ()


def test_span_surrounds_the_reactions_without_cutting_sentences():
    items = [(92, 99, "Eu falei que ia dar certo"), (100, 102, "Boa!"), (104, 110, "e agora")]
    (found,) = score_speech(transcript(*items), 600)
    assert (found.start, found.end) == (92, 110)  # 94 e 106 cairiam no meio das frases
    (short,) = score_speech(transcript(*items), 108)
    assert short.end == 108  # nunca passa do fim da mídia
    (alone,) = score_speech(transcript((300, 301, "Nossa!")), 600)
    assert (alone.start, alone.end) == (294, 305)


def test_no_reactions_or_no_speech_gives_nothing():
    assert score_speech(transcript(*chat()), 600) == ()
    assert score_speech(transcript(), 600) == ()


def test_transcript_validation_and_lookup():
    with pytest.raises(ValueError):
        TranscriptSegment(5, 4, "x")
    with pytest.raises(ValueError):
        transcript((5, 6, "b"), (1, 2, "a"))
    t = transcript((1, 3, "a"), (5, 8, "b"))
    assert t.segment_at(6).text == "b" and t.segment_at(4) is None


def test_reaction_at_the_very_end_of_the_media_is_ignored():
    found = score_speech(transcript((100, 101, "Boa!"), (600, 600, "Nossa!")), 600)
    assert [float(h.peak) for h in found] == [100.0]
