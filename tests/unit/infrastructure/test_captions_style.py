"""Estilo das legendas no ASS. O estilo padrão precisa gerar exatamente o ASS de antes da
Etapa 6.5 (os projetos antigos não podem mudar de cara)."""

from pathlib import Path

import pytest

from app.domain.captions import (
    CaptionBackground,
    CaptionPosition,
    CaptionSize,
    CaptionStyle,
)
from app.domain.errors import DomainValidationError
from app.domain.export.plan import CaptionCue, CueWord, RenderPlan, VideoSegment
from app.domain.project import FrameRate
from app.infrastructure.ffmpeg.captions_ass import ass_document

FIXTURES = Path(__file__).parents[2] / "fixtures" / "captions"


def plan(width=1080, height=1920, **kwargs):
    cues = (
        CaptionCue(0, 45, "Que jogada!", (CueWord(0, 20, "Que"), CueWord(20, 45, "jogada!"))),
        CaptionCue(50, 90, "Vamos {nessa}\n2º round \\N"),
    )
    return RenderPlan(
        FrameRate.FPS_30, width, height, 90, (VideoSegment(90),), (), captions=cues, **kwargs
    )


def test_default_style_is_exactly_the_phase_4_look():
    for name, (width, height) in {"em_pe": (1080, 1920), "deitado": (1920, 1080)}.items():
        expected = (FIXTURES / f"padrao_{name}.ass").read_text(encoding="utf-8")
        assert ass_document(plan(width, height)) == expected


def style_fields(document):
    line = next(line for line in document.splitlines() if line.startswith("Style: Default,"))
    names = [
        "Name",
        "Fontname",
        "Fontsize",
        "PrimaryColour",
        "SecondaryColour",
        "OutlineColour",
        "BackColour",
        "Bold",
        "Italic",
        "Underline",
        "StrikeOut",
        "ScaleX",
        "ScaleY",
        "Spacing",
        "Angle",
        "BorderStyle",
        "Outline",
        "Shadow",
        "Alignment",
        "MarginL",
        "MarginR",
        "MarginV",
        "Encoding",
    ]
    return dict(zip(names, line.removeprefix("Style: ").split(","), strict=True))


def dialogues(document):
    return [
        line.split(",,", 2)[-1] for line in document.splitlines() if line.startswith("Dialogue")
    ]


def test_every_field_reaches_the_ass():
    style = CaptionStyle(
        "Impact", CaptionSize.LARGE, CaptionPosition.TOP, "#FFE600", "#00C853",
        CaptionBackground.BOX, True,
    )  # fmt: skip
    document = ass_document(plan(caption_style=style))
    fields = style_fields(document)
    assert fields["Fontname"] == "Impact" and fields["Fontsize"] == str(round(1080 * 0.095))
    assert fields["PrimaryColour"] == "&H0000E6FF"  # #FFE600 em BGR
    assert (fields["BorderStyle"], fields["Alignment"]) == ("3", "8")
    assert fields["MarginV"] == str(round(1920 * 0.15))  # em pé: abaixo da barra do topo
    texts = dialogues(document)
    assert texts[0] == "{\\c&H53C800&}QUE{\\r} JOGADA!"
    assert texts[2] == "VAMOS \\{NESSA\\}\\N2º ROUND \\\u2060N"  # maiúsculas, texto literal


def test_no_highlight_and_shadow_only():
    style = CaptionStyle(
        highlight=None, background=CaptionBackground.NONE, position=CaptionPosition.MIDDLE
    )
    document = ass_document(plan(caption_style=style))
    fields = style_fields(document)
    assert (fields["Outline"], fields["Alignment"]) == ("0", "5") and fields["Shadow"] != "0"
    assert all("\\c" not in text for text in dialogues(document))
    assert len(dialogues(document)) == 2  # sem destaque, um evento por legenda


def test_style_validation():
    for bad in ({"font": "Comic Sans MS"}, {"text_color": "branco"}, {"highlight": "#12345"},
                {"size": "gigante"}, {"uppercase": 1}):  # fmt: skip
        with pytest.raises(DomainValidationError):
            CaptionStyle(**bad)
    assert CaptionStyle(text_color="#ffe600").text_color == "#FFE600"


def test_parts_and_the_paused_frame_keep_the_style():
    from app.application.use_cases import build_render_plan, build_still_plan
    from app.infrastructure.ffmpeg.render_parts import part_plan

    style = CaptionStyle("Bahnschrift", background=CaptionBackground.BOX)
    whole = plan(caption_style=style)
    assert part_plan(whole, 10, whole.video).caption_style == style
    from tests.unit.domain.test_adjustments import add, media
    from tests.unit.domain.test_adjustments import project as new_project

    from app.domain.captions import Caption, new_caption_id

    source = media(20)
    project = new_project(source)
    add(project, source, start=0, duration=60)
    caption = Caption(new_caption_id(), source.media_id, 0, 1500, "Oi")
    project.replace_captions({source.media_id}, (caption,))
    project.set_caption_style(style)
    assert build_render_plan(project).caption_style == style
    still = build_still_plan(project, 10)
    assert still.captions and still.caption_style == style
