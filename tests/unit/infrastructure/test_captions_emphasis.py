"""Cor das palavras marcadas no arquivo ASS, nos dois caminhos de desenho."""

from dataclasses import replace

import pytest

from app.domain.captions import CaptionAnimation, CaptionBackground, CaptionStyle
from app.domain.export.plan import CaptionCue, CueWord, RenderPlan, VideoSegment
from app.domain.project import FrameRate
from app.infrastructure.ffmpeg.captions_ass import ass_document, cue_events

WORDS = (CueWord(0, 10, "que"), CueWord(10, 20, "jogada"))
CUE = CaptionCue(0, 30, "que jogada", WORDS, emphasis=(1,))
RED, GOLD = r"{\c&H3D3DFF&}", r"{\c&H1DA8F2&}"


def document(cue, style):
    plan = RenderPlan(
        FrameRate.FPS_30, 1280, 720, 30, (VideoSegment(30),), (), captions=(cue,),
        caption_style=style,
    )  # fmt: skip
    return ass_document(plan)


def test_marked_word_keeps_its_color_and_the_spoken_one_wins():
    events = [(s, e, text) for s, e, text in cue_events(CUE)]
    assert events == [
        (0, 10, rf"{GOLD}que{{\r}} {RED}jogada{{\r}}"),
        (10, 20, rf"que {GOLD}jogada{{\r}}"),
        (20, 30, rf"que {RED}jogada{{\r}}"),
    ]
    plain = CaptionStyle(highlight=None, emphasis="#00E676")
    assert cue_events(CUE, plain) == [(0, 30, r"que {\c&H76E600&}jogada{\r}")]
    untimed = replace(CUE, words=())
    assert cue_events(untimed) == [(0, 30, rf"que {RED}jogada{{\r}}")]


def test_the_mark_survives_cutting_the_plan():
    part = CUE.shifted(12, 10)
    assert part.emphasis == part.full.emphasis == CUE.moved(5).emphasis == (1,)


@pytest.mark.parametrize("animation", [CaptionAnimation.BEAT, CaptionAnimation.TYPEWRITER])
def test_animated_captions_color_the_marked_word(animation):
    text = document(CUE, CaptionStyle(animation=animation))
    assert r"{\c&H3D3DFF&}" in text and text.count(r"\r") == 0


def test_box_stays_in_one_piece():
    style = CaptionStyle(background=CaptionBackground.BOX, highlight=None)
    text = document(CUE, style)
    boxes = [line for line in text.splitlines() if line.startswith("Dialogue: 0,")]
    assert boxes and all("3D3DFF" not in line for line in boxes)
    assert any("Letras" in line and "3D3DFF" in line for line in text.splitlines())
    without = document(replace(CUE, emphasis=()), style)
    assert "Letras" not in without


@pytest.mark.parametrize("background", list(CaptionBackground))
@pytest.mark.parametrize("animation", [CaptionAnimation.NONE, CaptionAnimation.BOUNCE])
def test_nothing_changes_without_marked_words(background, animation):
    style = CaptionStyle(background=background, animation=animation)
    cue = replace(CUE, emphasis=())
    assert document(cue, style) == document(cue, replace(style, emphasis="#00E676"))
