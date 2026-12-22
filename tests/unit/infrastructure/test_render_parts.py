"""Exportação em partes: divisão do vídeo, janelas de áudio e emenda exata das amostras."""

from fractions import Fraction
from itertools import pairwise

from tests.unit.infrastructure.test_render import NTSC, media

from app.domain.export.plan import (
    AudioPiece,
    CaptionCue,
    CueWord,
    RenderPlan,
    TransitionSegment,
    VideoSegment,
)
from app.infrastructure.ffmpeg.render import build_audio_window, needs_limiter
from app.infrastructure.ffmpeg.render_parts import (
    audio_windows,
    part_plan,
    split_video,
)

SOURCE = media()


def clip(frames=10):
    return VideoSegment(frames, SOURCE, Fraction(1))


def test_parts_respect_the_input_cap_keep_order_and_add_up():
    transition = TransitionSegment(5, clip(5), clip(5), "fade", "left")
    video = (clip(), VideoSegment(7), clip(), transition, clip(), clip())  # 6 entradas
    plan = RenderPlan(NTSC, 640, 360, 52, video, ())
    parts = split_video(plan, max_inputs=3)
    assert [len(segments) for _, segments in parts] == [3, 2, 1]  # transição inteira
    assert [segment for _, segments in parts for segment in segments] == list(video)
    assert [origin for origin, _ in parts] == [0, 27, 42]
    assert sum(sum(s.frames for s in segments) for _, segments in parts) == 52
    assert len(split_video(plan, max_inputs=1)) == 5  # um trecho sozinho sempre cabe
    by_chars = split_video(plan, max_inputs=99, max_chars=200)  # 90 caracteres por entrada
    assert [len(segments) for _, segments in by_chars] == [3, 1, 2]


def test_part_plan_moves_captions_to_the_part_time():
    cue = CaptionCue(8, 25, "Que jogada", (CueWord(8, 15, "Que"), CueWord(15, 25, "jogada")))
    plan = RenderPlan(NTSC, 640, 360, 30, (clip(), clip(), clip()), (), captions=(cue,))
    part = part_plan(plan, 10, (clip(),))
    assert part.total_frames == 10 and part.audio == ()
    assert part.captions == (
        CaptionCue(
            0,
            10,
            "Que jogada",
            (CueWord(0, 5, "Que"), CueWord(5, 10, "jogada")),
            CaptionCue(-2, 15, "Que jogada", (CueWord(-2, 5, "Que"), CueWord(5, 15, "jogada"))),
        ),
    )
    assert part_plan(plan, 20, (clip(),)).captions[0].end == 5


def piece(start_s, length_s, **kwargs):
    return AudioPiece(SOURCE, 1, Fraction(0), Fraction(start_s), Fraction(length_s), **kwargs)


def test_audio_windows_split_until_few_pieces_overlap():
    pieces = tuple(piece(k, 1) for k in range(8))  # um por segundo
    plan = RenderPlan(NTSC, 640, 360, 240, (clip(240),), pieces)
    windows = audio_windows(plan, 0, 240, max_inputs=3)
    assert windows[0][0] == 0 and windows[-1][1] == 240
    assert all(a[1] == b[0] for a, b in pairwise(windows))
    assert all(len(audio_windows(plan, s, e, 3)) == 1 for s, e in windows)
    assert audio_windows(plan, 0, 240, max_inputs=8) == [(0, 240)]


def test_audio_window_trims_pieces_that_started_before_and_lengths_telescope():
    plan = RenderPlan(
        NTSC, 640, 360, 90, (clip(90),), (piece(Fraction(1, 2), 2, fade_in=Fraction(1)),)
    )
    inputs, graph = build_audio_window(plan, 30, 90)  # janela começa em 1,001 s
    assert len(inputs) == 1
    assert "afade=t=in:st=0:d=1.000000,atrim=start_sample=24048," in graph  # fade antes do corte
    assert "adelay=delays=0S" in graph
    lengths = [
        int(build_audio_window(plan, s, e)[1].rsplit("end_sample=", 1)[1].split("[")[0])
        for s, e in ((0, 30), (30, 61), (61, 90))
    ]
    assert sum(lengths) == 144144  # 90 quadros NTSC a 48 kHz, sem sobra nem falta
    silent = build_audio_window(plan, 80, 90)
    assert silent[0] == [] and "anullsrc" in silent[1]


def test_limiter_is_decided_for_the_whole_plan():
    one = RenderPlan(NTSC, 640, 360, 30, (clip(30),), (piece(0, 1),))
    assert not needs_limiter(one)
    assert needs_limiter(RenderPlan(NTSC, 640, 360, 30, (clip(30),), (piece(0, 1),) * 2))
    assert needs_limiter(RenderPlan(NTSC, 640, 360, 30, (clip(30),), (piece(0, 1, volume=120),)))
