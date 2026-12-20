from fractions import Fraction
from pathlib import Path

import pytest

from app.domain.export.plan import CaptionCue, CueWord, RenderError, RenderPlan, VideoSegment
from app.domain.project import FrameRate
from app.infrastructure.ffmpeg import CommandResult, FFmpegRenderer
from app.infrastructure.ffmpeg.captions_ass import (
    FONT_FILE,
    ass_document,
    ass_time,
    cue_events,
    escape,
)
from app.infrastructure.ffmpeg.render import build_graph


@pytest.mark.parametrize("rate", [FrameRate.NTSC_29_97, FrameRate.FPS_30, FrameRate.FPS_60])
def test_event_times_cover_exactly_the_frames(rate):
    """O libass mostra um evento em [início, fim); o quadro n aparece no instante n/taxa."""
    fps = rate.as_fraction()

    def seconds(text):
        hours, minutes, rest = text.split(":")
        return int(hours) * 3600 + int(minutes) * 60 + Fraction(rest)

    for frame in range(1, 4000, 7):
        shown = seconds(ass_time(frame, fps))
        assert (frame - 1) / fps < shown <= frame / fps
        # o tocador recebe milissegundos truncados: continua do lado certo
        assert int((frame - 1) / fps * 1000) < shown * 1000 <= int(frame / fps * 1000)


def test_hours_minutes_and_hundredths():
    assert ass_time(0, Fraction(30)) == "0:00:00.00"
    assert ass_time(30 * 3723 + 15, Fraction(30)) == "1:02:03.50"


def test_typed_text_never_becomes_a_command():
    assert escape("{\\b1}oi") == "\\{\\\u2060b1\\}oi"
    assert escape("a\\Nb") == "a\\\u2060Nb"
    assert "{" not in escape("{x}").replace("\\{", "")


def test_line_breaks_and_spoken_word_highlight():
    words = (CueWord(0, 10, "Que"), CueWord(12, 20, "jogada!"))
    cue = CaptionCue(0, 30, "Que\njogada!", words)
    events = cue_events(cue)
    assert [(a, b) for a, b, _ in events] == [(0, 10), (10, 12), (12, 20), (20, 30)]
    assert events[0][2] == "{\\c&H1DA8F2&}Que{\\r}\\Njogada!"
    assert events[1][2] == events[3][2] == "Que\\Njogada!"
    assert events[2][2] == "Que\\N{\\c&H1DA8F2&}jogada!{\\r}"


def test_edited_text_with_other_words_is_shown_without_highlight():
    cue = CaptionCue(5, 9, "Outro texto aqui", (CueWord(5, 9, "Oi"),))
    assert cue_events(cue) == [(5, 9, "Outro texto aqui")]


def test_size_and_margins_follow_the_frame():
    def style(width, height):
        plan = RenderPlan(FrameRate.FPS_30, width, height, 1, (VideoSegment(1),), ())
        line = next(x for x in ass_document(plan).splitlines() if x.startswith("Style:"))
        fields = line.split(",")
        return int(fields[2]), int(fields[-2])  # tamanho, margem de baixo

    assert style(1920, 1080) == (81, 86)
    assert style(1080, 1920) == (81, 422)  # em pé: mais alto, longe dos botões das redes
    assert style(1280, 720) == (54, 58)


def cued_plan():
    return RenderPlan(
        FrameRate.FPS_30, 640, 360, 30, (VideoSegment(30),), (),
        captions=(CaptionCue(3, 9, "Oi"),),
    )  # fmt: skip


def test_graph_draws_captions_last_with_relative_names():
    _, graph, _ = build_graph(cued_plan())
    assert graph.endswith("[base]ass=filename=legendas.ass:fontsdir=fontes[video]")
    _, plain, _ = build_graph(RenderPlan(FrameRate.FPS_30, 640, 360, 1, (VideoSegment(1),), ()))
    assert "ass=" not in plain


def fonts(tmp_path):
    folder = tmp_path / "fontes"
    folder.mkdir()
    (folder / FONT_FILE).write_bytes(b"ttf")
    return folder


def test_export_writes_subtitles_and_font_next_to_the_graph(tmp_path):
    seen = {}

    def streamer(args, on_line, check_cancelled=None, cwd=None):
        seen["ass"] = (cwd / "legendas.ass").read_text(encoding="utf-8")
        seen["font"] = (cwd / "fontes" / FONT_FILE).read_bytes()
        Path(args[-1]).write_bytes(b"video")
        return CommandResult(0, "", "")

    engine = FFmpegRenderer(
        Path("ffmpeg.exe"), runner=lambda *a, **k: CommandResult(0, "", ""),
        streamer=streamer, fonts=fonts(tmp_path),
    )  # fmt: skip
    engine.render(cued_plan(), tmp_path / "saida.mp4", lambda _f: None, lambda: None)
    assert "Dialogue: 0,0:00:00.10,0:00:00.30,Default,,0,0,0,,Oi" in seen["ass"]
    assert seen["font"] == b"ttf"


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [({"captions_supported": False}, "libass"), ({"fonts": None}, "fonte")],
)
def test_no_libass_or_no_font_is_a_clear_error(tmp_path, kwargs, message):
    options = {"fonts": fonts(tmp_path), **kwargs}
    engine = FFmpegRenderer(
        Path("ffmpeg.exe"), runner=lambda *a, **k: CommandResult(0, "", ""), **options
    )
    with pytest.raises(RenderError, match=message):
        engine.render(cued_plan(), tmp_path / "saida.mp4", lambda _f: None, lambda: None)
    assert not (tmp_path / "saida.mp4").exists()


def test_still_cache_follows_the_caption_text(tmp_path):
    calls = []

    def runner(args, timeout, check_cancelled=None, cwd=None):
        calls.append(cwd)
        Path(args[-1]).write_bytes(b"png")
        return CommandResult(0, "", "")

    engine = FFmpegRenderer(Path("ffmpeg.exe"), runner=runner, fonts=fonts(tmp_path))
    first = engine.render_still(cued_plan(), tmp_path / "q")
    assert engine.render_still(cued_plan(), tmp_path / "q") == first
    other = RenderPlan(FrameRate.FPS_30, 640, 360, 30, (VideoSegment(30),), (),
                       captions=(CaptionCue(3, 9, "Tchau"),))  # fmt: skip
    assert engine.render_still(other, tmp_path / "q") != first
    assert len(calls) == 2 and all(cwd is not None for cwd in calls)
