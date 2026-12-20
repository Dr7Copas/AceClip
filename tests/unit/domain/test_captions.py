"""Legendas presas ao tempo da gravação: validação, montagem, edição e posição na timeline."""

from dataclasses import replace
from fractions import Fraction

import pytest

from app.domain.captions import (
    Caption,
    CaptionParams,
    CaptionWord,
    captions_from_transcript,
    captions_on_timeline,
    edit_text,
    retime,
    sorted_captions,
)
from app.domain.errors import DomainValidationError
from app.domain.frame_rate import FrameRate
from app.domain.speech import Transcript, TranscriptSegment, TranscriptWord
from app.domain.timeline import Clip, Timeline, Track, TrackKind

MEDIA = "11111111-1111-4111-8111-111111111111"
OTHER = "22222222-2222-4222-8222-222222222222"
RATE = FrameRate.FPS_30


def cap(n, start, end, text="Boa", words=(), media=MEDIA):
    return Caption(f"aaaa0000-0000-4000-8000-{n:012d}", media, start, end, text, words)


def test_text_is_normalized_and_validated():
    assert cap(1, 0, 10, "  Que   jogada \n\n  incrível  ").text == "Que jogada\nincrível"
    for bad in ("", "  \n ", "x" * 201, "a\x07b"):
        with pytest.raises(DomainValidationError):
            cap(1, 0, 10, bad)
    for start, end in ((5, 5), (5, 4), (-1, 3)):
        with pytest.raises(DomainValidationError):
            cap(1, start, end)
    with pytest.raises(DomainValidationError, match="fora do tempo"):
        cap(1, 100, 200, "Boa", (CaptionWord(50, 150, "Boa"),))


def test_captions_of_one_recording_never_overlap():
    first, second = cap(1, 0, 1000), cap(2, 1000, 2000)
    assert sorted_captions((second, first)) == (first, second)
    other_media = cap(3, 500, 1500, media=OTHER)
    assert len(sorted_captions((first, second, other_media))) == 3
    with pytest.raises(DomainValidationError, match="mesmo tempo"):
        sorted_captions((first, cap(4, 900, 1200)))
    with pytest.raises(DomainValidationError, match="repetidas"):
        sorted_captions((first, first))


def words(*items):
    return tuple(TranscriptWord(a, b, t) for a, b, t in items)


def test_transcript_becomes_short_captions_only_inside_the_used_ranges():
    spoken = words((1.0, 1.3, "Boa!"), (1.4, 1.7, "Nossa,"), (1.7, 2.0, "que"),
                   (2.0, 2.5, "jogada"), (2.5, 3.2, "inacreditável,"), (3.2, 3.6, "pessoal!"),
                   (10.0, 10.4, "Fora"), (10.4, 10.8, "daqui."))  # fmt: skip
    transcript = Transcript("pt", (TranscriptSegment(1.0, 3.6, "...", spoken[:6]),
                                   TranscriptSegment(10.0, 10.8, "...", spoken[6:])))  # fmt: skip

    found = captions_from_transcript(MEDIA, transcript, [(0.0, 5.0)])

    assert [c.text for c in found] == ["Boa! Nossa, que jogada", "inacreditável, pessoal!"]
    assert all(len(c.text) <= 32 for c in found)
    assert (found[0].start_ms, found[0].end_ms) == (1000, 2500)
    assert [w.text for w in found[0].words] == ["Boa!", "Nossa,", "que", "jogada"]
    short = captions_from_transcript(MEDIA, transcript, [(0.0, 20.0)], CaptionParams(max_ms=800))
    assert all(c.end_ms - c.start_ms <= 800 for c in short)
    assert captions_from_transcript(MEDIA, transcript, [(9.0, 12.0)])[0].text == "Fora daqui."


def test_pauses_split_and_segments_without_words_still_work():
    spoken = words((0.0, 0.4, "Vai"), (2.0, 2.4, "agora"))
    transcript = Transcript("pt", (TranscriptSegment(0.0, 2.4, "Vai agora", spoken),
                                   TranscriptSegment(5.0, 6.0, "Sem tempos")))  # fmt: skip
    found = captions_from_transcript(MEDIA, transcript, [(0.0, 10.0)])
    assert [c.text for c in found] == ["Vai", "agora", "Sem tempos"]


def test_editing_keeps_word_times_only_when_the_words_stay_the_same():
    timed = cap(1, 0, 1000, "que jogada",
                (CaptionWord(0, 400, "que"), CaptionWord(400, 1000, "jogada")))  # fmt: skip
    cased = edit_text(timed, "Que jogada!")
    assert [w.text for w in cased.words] == ["Que", "jogada!"] and cased.words[1].start_ms == 400
    changed = edit_text(timed, "Que defesa!")
    assert changed.text == "Que defesa!" and changed.words == ()
    assert edit_text(timed, "que - jogada").words == ()  # outra contagem de palavras


def test_retime_cuts_words_or_drops_them():
    timed = cap(1, 0, 1000, "que jogada",
                (CaptionWord(0, 400, "que"), CaptionWord(400, 1000, "jogada")))  # fmt: skip
    longer = retime(timed, 0, 1500)
    assert longer.end_ms == 1500 and len(longer.words) == 2
    shorter = retime(timed, 0, 700)
    assert shorter.words[1].end_ms == 700
    assert retime(timed, 500, 1000).words == ()  # "que" ficou de fora: sem tempo por palavra


def video(clip_id, start, duration, source_in, speed=Fraction(1), link=None, media=MEDIA):
    return Clip(clip_id, media, TrackKind.VIDEO, 0, start, duration, Fraction(source_in), link,
                speed=speed)  # fmt: skip


def audio(clip_id, start, duration, source_in, link=None):
    return Clip(clip_id, MEDIA, TrackKind.AUDIO, 1, start, duration, Fraction(source_in), link)


def timeline(*clips):
    vids = tuple(c for c in clips if c.kind is TrackKind.VIDEO)
    auds = tuple(c for c in clips if c.kind is TrackKind.AUDIO)
    return Timeline(
        (
            Track("bbbb0000-0000-4000-8000-000000000001", TrackKind.VIDEO, vids),
            Track("bbbb0000-0000-4000-8000-000000000002", TrackKind.AUDIO, auds),
        )
    )


V1 = "cccc0000-0000-4000-8000-000000000001"
V2 = "cccc0000-0000-4000-8000-000000000002"
A1 = "cccc0000-0000-4000-8000-000000000003"
LINK = "dddd0000-0000-4000-8000-000000000001"


def test_captions_follow_trims_moves_and_speed():
    caption = cap(1, 12000, 13000, "Boa",
                  (CaptionWord(12000, 12500, "Bo"), CaptionWord(12500, 13000, "a")))  # fmt: skip
    # clipe na timeline aos 100 quadros, começando aos 10 s da gravação
    placed = captions_on_timeline(timeline(video(V1, 100, 300, 10)), [caption], RATE)
    assert [(p.start, p.end, p.clip_id) for p in placed] == [(160, 190, V1)]
    assert [(w.start, w.end) for w in placed[0].words] == [(160, 175), (175, 190)]
    # o mesmo clipe movido e com o início cortado em 1 s: a legenda acompanha
    moved = captions_on_timeline(timeline(video(V1, 400, 270, 11)), [caption], RATE)
    assert [(p.start, p.end) for p in moved] == [(430, 460)]
    # 2x: metade do tempo de tela
    fast = captions_on_timeline(timeline(video(V1, 0, 300, 10, Fraction(2))), [caption], RATE)
    assert [(p.start, p.end) for p in fast] == [(30, 45)]


def test_edges_cut_the_caption_and_tiny_leftovers_vanish():
    caption = cap(1, 9000, 11000)
    # o clipe começa aos 10 s: sobra 1 s visível
    assert [(p.start, p.end) for p in captions_on_timeline(
        timeline(video(V1, 0, 300, 10)), [caption], RATE)] == [(0, 30)]  # fmt: skip
    # sobra 0,2 s: some
    assert (
        captions_on_timeline(timeline(video(V1, 0, 300, Fraction(108, 10))), [caption], RATE) == ()
    )
    # fora do clipe: nada
    assert captions_on_timeline(timeline(video(V1, 0, 30, 0)), [caption], RATE) == ()


def test_linked_clips_show_once_and_two_uses_show_twice():
    caption = cap(1, 1000, 2000)
    linked = timeline(video(V1, 0, 90, 0, link=LINK), audio(A1, 0, 90, 0, link=LINK))
    assert len(captions_on_timeline(linked, [caption], RATE)) == 1
    twice = timeline(video(V1, 0, 90, 0), video(V2, 200, 90, 0))
    assert [p.start for p in captions_on_timeline(twice, [caption], RATE)] == [30, 230]
    other = replace(caption, media_id=OTHER)
    assert captions_on_timeline(twice, [other], RATE) == ()


def test_screen_time_goes_back_to_recording_time_at_any_speed():
    clip = video(V1, 100, 300, Fraction(21, 2), Fraction(2))  # começa aos 10,5 s, 2x
    for seconds in (Fraction(21, 2), Fraction(12), Fraction(7919, 1000)):
        frame = clip.frame_at(seconds, RATE)
        assert clip.source_at(frame, RATE) == seconds
    assert clip.source_at(Fraction(130), RATE) == Fraction(25, 2)  # 1 s de tela = 2 s


def test_placement_matches_the_exact_frame_math():
    clip = video(V1, 37, 900, Fraction(3, 7), Fraction(3, 2))
    caption = cap(1, 1234, 5678, "x", (CaptionWord(1234, 2000, "x"),))
    (placed,) = captions_on_timeline(timeline(clip), [caption], FrameRate.NTSC_29_97)
    exact = clip.frame_at(Fraction(1234, 1000), FrameRate.NTSC_29_97)
    assert placed.start == round(exact) or abs(placed.start - exact) <= Fraction(1, 2)
    exact_end = clip.frame_at(Fraction(5678, 1000), FrameRate.NTSC_29_97)
    assert abs(placed.end - exact_end) <= Fraction(1, 2)
