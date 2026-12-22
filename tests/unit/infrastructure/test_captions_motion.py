"""Legendas animadas no ASS: um corte não recomeça o movimento, e a palavra em destaque não
desfaz o tamanho nem mostra letras escondidas."""

from dataclasses import replace

import pytest

from app.domain.captions import CaptionAnimation, CaptionBackground, CaptionPosition, CaptionStyle
from app.domain.export.plan import CaptionCue, CueWord, RenderPlan, VideoSegment
from app.domain.project import FrameRate
from app.infrastructure.ffmpeg.captions_ass import ass_document, ass_time

RATE = FrameRate.FPS_30
WORDS = (CueWord(0, 20, "Que"), CueWord(20, 40, "{jogada}"), CueWord(40, 60, "é"))
CUE = CaptionCue(0, 60, "Que {jogada} é", WORDS)
MOVING = [kind for kind in CaptionAnimation if kind is not CaptionAnimation.NONE]


def document(cues, frames, **style):
    return ass_document(RenderPlan(
        RATE, 1080, 1920, frames, (VideoSegment(frames),), (), captions=tuple(cues),
        caption_style=CaptionStyle(**style),
    ))  # fmt: skip


def by_frame(cues, frames, **style):
    """O que está na tela em cada quadro."""
    events = [
        line.removeprefix("Dialogue: ").split(",", 3)
        for line in document(cues, frames, **style).splitlines()
        if line.startswith("Dialogue")
    ]
    times = [ass_time(n, RATE.as_fraction()) for n in range(frames)]
    return [[(e[0], e[3]) for e in events if e[1] <= time < e[2]] for time in times]


@pytest.mark.parametrize("kind", MOVING)
@pytest.mark.parametrize("position", list(CaptionPosition))
def test_every_cut_shows_the_same_frames_as_the_whole_caption(kind, position):
    style = {"animation": kind, "position": position, "glow": "#00E5FF"}
    whole = by_frame([CUE], 60, **style)
    assert len({str(frame) for frame in whole}) > 3
    for origin, frames in ((7, 30), (3, 1), (25, 35)):
        assert by_frame([CUE.shifted(origin, frames)], frames, **style) == whole[origin:][:frames]


def test_the_highlight_only_changes_the_color_back():
    text = document([CUE], 60, animation=CaptionAnimation.ZOOM)
    assert "\\r" not in text and "{\\c&H1DA8F2&}Que{\\c&HFFFFFF&}" in text


def test_typing_hides_the_rest_and_keeps_the_text_literal():
    frames = by_frame([CUE], 60, animation=CaptionAnimation.TYPEWRITER, highlight=None)
    hidden = "{\\1a&HFF&\\3a&HFF&\\4a&HFF&}"
    assert frames[0][0][1].endswith(f"Q{hidden}ue {hidden}\\{{jogada\\}} {hidden}é")
    assert frames[-1][0][1].endswith(",,Que \\{jogada\\} é")


def test_the_box_stays_whole_while_the_words_appear():
    text = document([CUE], 60, animation=CaptionAnimation.WORD_BY_WORD,
                    background=CaptionBackground.BOX)  # fmt: skip
    assert "\\1a&HFF&" in text and "\\3a" not in text


def test_growing_keeps_the_same_share_of_the_line():
    """Margens e letras crescem juntas: a quebra de linha não muda."""
    for line in document([CUE], 60, animation=CaptionAnimation.BEAT).splitlines():
        if not line.startswith("Dialogue"):
            continue
        fields = line.split(",", 9)
        scale = float(line.split("\\fscx")[1].split("\\")[0]) / 100 if "fscx" in line else 1
        room = 1080 - int(fields[5]) - int(fields[6])
        assert room / scale == pytest.approx(1080 * 0.8, abs=2)


def test_edited_text_without_times_still_moves():
    cue = replace(CUE, text="Texto novo aqui", words=())
    assert len({str(f) for f in by_frame([cue], 60, animation=CaptionAnimation.BEAT)}) > 3


def style_line(**style):
    lines = document([CUE], 60, **style).splitlines()
    return next(line for line in lines if line.startswith("Style: Default,")).split(",")


def test_fine_adjustments_reach_the_style():
    plain = style_line()
    changed = style_line(scale=200, spacing=10, shadow=100)
    assert int(changed[2]) == 2 * int(plain[2]) and changed[13] == "16.2"
    assert float(changed[17]) > 0 == float(plain[17])
    assert style_line(shadow=0, background=CaptionBackground.NONE)[17] == "0.0"


@pytest.mark.parametrize("position", list(CaptionPosition))
def test_height_moves_down_when_positive_and_stays_on_screen(position):
    def place(offset):
        style = {"position": position, "offset_y": offset}
        if position is CaptionPosition.MIDDLE:
            text = document([CUE], 60, **style)
            return int(text.split("\\pos(540,")[1].split(")")[0]) if offset else 960
        margin = int(style_line(**style)[21])
        return margin if position is CaptionPosition.TOP else 1920 - margin

    assert place(-50) < place(-10) < place(0) < place(10) < place(50)
    assert place(-50) > 0 and place(50) < 1920


def seconds(text):
    hours, minutes, rest = text.split(":")
    return int(hours) * 3600 + int(minutes) * 60 + float(rest)


@pytest.mark.parametrize("rate", [FrameRate.FPS_30, FrameRate.NTSC_29_97, FrameRate.FPS_60])
def test_a_frame_that_arrives_a_little_early_still_finds_its_event(rate):
    cue = CaptionCue(0, 60, "Que jogada", ())
    style = CaptionStyle(animation=CaptionAnimation.SHAKE, animation_speed=400)
    text = ass_document(RenderPlan(
        rate, 1080, 1920, 60, (VideoSegment(60),), (), captions=(cue,), caption_style=style
    ))  # fmt: skip
    events = [line.split(",")[1:3] for line in text.splitlines() if line.startswith("Dialogue")]
    starts = [seconds(start) for start, _end in events]
    frame_seconds = 1 / rate.as_float()
    assert starts[0] == 0 and len(events) > 25
    for start in starts[1:]:
        number = round((start + 0.009) / frame_seconds)  # o quadro em que o evento começa
        assert (number - 1) * frame_seconds + 0.002 < start < number * frame_seconds - 0.003
    assert [end for _start, end in events[:-1]] == [start for start, _end in events[1:]]
