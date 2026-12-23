"""Rampa de velocidade na exportação: o quadro certo a cada instante, som no lugar e na
duração exata, e o mesmo resultado em partes, no preview e no quadro pausado."""

import array
import subprocess
from dataclasses import replace
from fractions import Fraction

import pytest
from tests.integration.test_render_real import binaries, export, lavfi, make, probe, project_with

from app.application.commands.timeline import (
    AddMediaToTimeline,
    SetAnimation,
    SetSpeed,
    SetTransition,
    SplitClip,
    execute,
)
from app.application.use_cases import ExportService, build_still_plan
from app.application.use_cases.effect_preview import chunk_plan, effect_chunks
from app.application.use_cases.speed_ramp import CurvePoint, RampShape, plan_ramp, shape
from app.domain.project import FrameRate, Resolution
from app.domain.timeline import (
    AnimatedValue,
    ClipEffect,
    EffectKind,
    Keyframe,
    Timeline,
    TrackKind,
    Transition,
    TransitionKind,
)
from app.infrastructure.ffmpeg import FFmpegRenderer

__all__ = ["binaries", "make"]
pytestmark = pytest.mark.integration
SECONDS = 9
CURVE = (
    CurvePoint(Fraction(1, 9), 100),
    CurvePoint(Fraction(4, 9), 400),
    CurvePoint(Fraction(7, 9), 40),
)


@pytest.fixture
def source(make):
    """O brilho diz o quadro (conta de 180 em 180) e há um bipe a cada meio segundo (de 60 ms:
    em 4x o próprio atempo pula sons de 10 ms)."""
    return make(
        "conta.mp4",
        *lavfi(f"color=black:s=320x180:r=30:d={SECONDS},"
               r"geq=lum='40+mod(N\,180)':cb=128:cr=128"),
        *lavfi(f"aevalsrc='0.7*sin(2*PI*1500*t)*lt(mod(t\\,0.5)\\,0.06)*gt(t\\,0.2)':s=48000:d={SECONDS}"),
        "-c:v", "libx264", "-qp", "4", "-pix_fmt", "yuv420p", "-c:a", "pcm_s16le", "-f", "mov",
    )  # fmt: skip


def ramped(binaries, source, curve=CURVE):
    project = project_with(binaries, [(source, SECONDS * 30)], rate=FrameRate.FPS_30,
                           resolution=Resolution(320, 180))  # fmt: skip
    clip = project.timeline.tracks[0].clips[0]
    state = plan_ramp(project, clip.clip_id, curve, push=False).applied_to(project.state())
    project.restore(state)
    return project


def luma(binaries, path):
    data = subprocess.run(
        [str(binaries.ffmpeg), "-v", "error", "-i", str(path), "-vf", "crop=16:16:152:82",
         "-pix_fmt", "yuv420p", "-f", "rawvideo", "-"],
        check=True, capture_output=True,
    ).stdout  # fmt: skip
    size = 16 * 16 * 3 // 2
    return [sum(data[i : i + 256]) / 256 for i in range(0, len(data), size)]


def expected(project, frame):
    clip = next(c for c in project.timeline.tracks[0].clips if c.start <= frame < c.end)
    return clip.source_at(frame, project.frame_rate) * 30, clip.speed_at(frame, project.frame_rate)


def gap(value, number):
    return (value - 40 - float(number) + 90) % 180 - 90


def sound(binaries, path):
    data = subprocess.run(
        [str(binaries.ffmpeg), "-v", "error", "-i", str(path), "-vn", "-ac", "1", "-ar", "48000",
         "-f", "s16le", "-"], check=True, capture_output=True,
    ).stdout  # fmt: skip
    return array.array("h", data[: len(data) // 2 * 2])


def test_every_frame_and_every_click_is_in_its_place(binaries, source, tmp_path):
    project = ramped(binaries, source)
    output = export(binaries, project, tmp_path / "saida.mp4")

    total = project.timeline.duration
    streams, _ = probe(binaries, output)
    assert int(streams["video"]["nb_read_frames"]) == total
    frames = luma(binaries, output)
    for number, value in enumerate(frames):
        wanted, speed = expected(project, number)
        # o fps escolhe o quadro mais próximo: até um quadro de tela, mais a compressão
        assert abs(gap(value, wanted)) <= float(speed) + 1.5, number

    samples = sound(binaries, output)
    assert abs(len(samples) / 48000 - total / 30) < 0.05
    audio = project.timeline.tracks[1].clips[0]
    late = []
    for half in range(1, 2 * SECONDS):
        place = audio.frame_at(Fraction(half, 2), project.frame_rate) / 30
        if not 0.1 < place < total / 30 - 0.1:
            continue
        middle = round(place * 48000)
        window = samples[middle - 2880 : middle + 2880]
        loud = next((n for n, v in enumerate(window) if abs(v) > 4000), None)
        assert loud is not None, half
        late.append((loud - 2880) / 48)
    assert len(late) > 10 and max(map(abs, late)) < 40, late
    assert abs(sum(late[-4:]) / 4) < 25  # não acumula


def test_parts_preview_and_paused_frame_match_the_whole(binaries, source, tmp_path):
    project = ramped(binaries, source)
    video = project.timeline.tracks[0].clips[0]
    keys = (Keyframe(Fraction(2), 100), Keyframe(Fraction(5), 220))
    execute(project, SetAnimation(video.clip_id, "zoom", AnimatedValue(100, keys)))
    whole = luma(binaries, export(binaries, project, tmp_path / "inteiro.mp4"))
    for frame in (40, 77, 130):
        target = next(c for c in project.timeline.tracks[0].clips if c.start < frame < c.end)
        execute(project, SplitClip(target.clip_id, frame))
    engine = FFmpegRenderer(binaries.ffmpeg, max_inputs=2)
    parts = luma(binaries, export(binaries, project, tmp_path / "partes.mp4", engine=engine))
    assert len(parts) == len(whole)
    assert max(abs(a - b) for a, b in zip(whole, parts, strict=True)) < 4.5

    seen = 0
    renderer = FFmpegRenderer(binaries.ffmpeg)
    for chunk in effect_chunks(project):
        shown = luma(binaries, renderer.render_preview(chunk_plan(project, chunk), tmp_path / "t"))
        for n in range(chunk.start, chunk.end):
            assert abs(shown[n - chunk.start] - whole[n]) < 4.5, n
            seen += 1
    assert seen == project.timeline.duration
    for n in (20, 60, 100):
        picture = ExportService(renderer).still(build_still_plan(project, n), tmp_path / "q")
        assert abs(luma(binaries, picture)[0] - whole[n]) < 4.5


def test_volume_keyframes_follow_the_file_time(binaries, make, tmp_path):
    tone = make("tom.mov", *lavfi("color=gray:s=64x36:r=30:d=8"), *lavfi("sine=f=500:d=8"),
                "-c:a", "pcm_s16le")  # fmt: skip
    project = project_with(binaries, [(tone, 240)], rate=FrameRate.FPS_30,
                           resolution=Resolution(64, 36))  # fmt: skip
    clip = project.timeline.tracks[0].clips[0]
    curve = shape(RampShape.SPEED_UP, 100, 400)
    project.restore(plan_ramp(project, clip.clip_id, curve, False).applied_to(project.state()))
    audio = project.timeline.tracks[1].clips[0]
    volume = AnimatedValue(100, (Keyframe(Fraction(6), 100), Keyframe(Fraction(61, 10), 0)))
    execute(project, SetAnimation(audio.clip_id, "volume", volume))
    samples = sound(binaries, export(binaries, project, tmp_path / "v.mp4"))
    silent = audio.frame_at(Fraction(61, 10), project.frame_rate) / 30
    last = max(n for n, v in enumerate(samples) if abs(v) > 300) / 48000
    assert abs(last - float(silent)) < 0.04


def test_a_long_ramp_has_the_exact_length(binaries, make, tmp_path):
    long = make("longo.mov", *lavfi("color=gray:s=64x36:r=30:d=300"),
                *lavfi("anoisesrc=d=300:a=0.2"), "-preset", "ultrafast",
                "-c:a", "pcm_s16le")  # fmt: skip
    project = project_with(binaries, [(long, 9000)], rate=FrameRate.FPS_30,
                           resolution=Resolution(64, 36))  # fmt: skip
    clip = project.timeline.tracks[0].clips[0]
    curve = shape(RampShape.SLOW_MIDDLE, 50, 200)
    project.restore(plan_ramp(project, clip.clip_id, curve, False).applied_to(project.state()))
    streams, _ = probe(binaries, export(binaries, project, tmp_path / "l.mp4"))
    assert int(streams["video"]["nb_read_frames"]) == project.timeline.duration
    assert abs(float(streams["audio"]["duration"]) - project.timeline.duration / 30) < 0.05


def test_the_clip_after_it_is_pushed_with_its_sound(binaries, source, make, tmp_path):
    project = ramped(binaries, source, ())
    execute(project, AddMediaToTimeline(project.media[0].media_id, start=270, duration=30))
    first = project.timeline.tracks[0].clips[0]
    plan = plan_ramp(project, first.clip_id, shape(RampShape.SLOW_MIDDLE, 25, 100), True)
    project.restore(plan.applied_to(project.state()))
    video, audio = (t.clips for t in project.timeline.tracks)
    assert plan.missing == 0 and video[1].start == video[0].end == audio[1].start > 270
    frames = luma(binaries, export(binaries, project, tmp_path / "e.mp4"))
    assert abs(gap(frames[video[1].start], 0)) < 2.5
    assert video[0].kind is TrackKind.VIDEO and replace(video[1], ramp=()) == video[1]


def test_the_sound_has_no_hole_at_cuts_or_at_the_end(binaries, make, tmp_path):
    hum = make("som.mov", *lavfi("color=gray:s=64x36:r=30:d=12"),
               *lavfi("anoisesrc=r=48000:d=12:a=0.4:seed=3"), "-c:a", "pcm_s16le")  # fmt: skip
    project = project_with(binaries, [(hum, 270)], rate=FrameRate.FPS_30,
                           resolution=Resolution(64, 36))  # fmt: skip
    clip = project.timeline.tracks[0].clips[0]
    project.restore(plan_ramp(project, clip.clip_id, CURVE, False).applied_to(project.state()))
    total = project.timeline.duration
    for frame in (45, 80, total - 40):  # subindo, no rápido e na câmera lenta
        target = next(c for c in project.timeline.tracks[0].clips if c.start < frame < c.end)
        execute(project, SplitClip(target.clip_id, frame))
    samples = sound(binaries, export(binaries, project, tmp_path / "s.mp4"))
    step = 480  # 10 ms
    end = total * 1600
    levels = [
        (sum(v * v for v in samples[n : n + step]) / step) ** 0.5 for n in range(0, end, step)
    ]
    usual = sorted(levels)[len(levels) // 2]
    quiet = [n * 10 for n, level in enumerate(levels) if level < usual * 0.4]
    assert not [ms for ms in quiet if ms < total / 30 * 1000 - 30], (quiet, total / 30)


def test_animated_effects_color_and_framing_follow_the_file_time(binaries, make, tmp_path):
    """O mesmo instante do arquivo tem a mesma cara com e sem rampa."""
    still = make("cena.mp4", *lavfi("smptebars=s=320x180:r=30:d=9"), "-c:v", "libx264",
                 "-qp", "4", "-pix_fmt", "yuv420p")  # fmt: skip

    def animated(low, high):
        return AnimatedValue(low, (Keyframe(Fraction(2), low), Keyframe(Fraction(6), high)))

    looks = {
        name: {name: animated(low, high)}
        for name, low, high in (
            ("brightness", -20, 40), ("saturation", 0, -80), ("focus_x", 0, 80)
        )
    }  # fmt: skip
    looks["focus_x"]["zoom"] = AnimatedValue(200)
    for kind in EffectKind:
        if kind is not EffectKind.LUT:
            looks[kind.value] = {"effects": (ClipEffect(kind, animated(0, 90)),)}
    renderer = FFmpegRenderer(binaries.ffmpeg)

    def frames(project, name):
        output = export(binaries, project, tmp_path / name, engine=renderer)
        data = subprocess.run(
            [str(binaries.ffmpeg), "-v", "error", "-i", str(output), "-vf", "scale=32:18",
             "-pix_fmt", "rgb24", "-f", "rawvideo", "-"], check=True, capture_output=True,
        ).stdout  # fmt: skip
        size = 32 * 18 * 3
        return [data[i : i + size] for i in range(0, len(data), size)]

    for name, change in looks.items():
        plain = project_with(binaries, [(still, 270)], rate=FrameRate.FPS_30,
                             resolution=Resolution(320, 180))  # fmt: skip
        clip = plain.timeline.tracks[0].clips[0]
        track = replace(plain.timeline.tracks[0], clips=(replace(clip, **change),))
        plain.restore(replace(plain.state(), timeline=Timeline((track,))))
        straight = frames(plain, f"{name}_a.mp4")
        state = plan_ramp(plain, clip.clip_id, CURVE, push=False).applied_to(plain.state())
        plain.restore(state)
        curved = frames(plain, f"{name}_b.mp4")
        assert len(curved) == plain.timeline.duration
        if name in ("shake", "glitch", "vhs"):  # o ritmo delas é o da tela, não o do arquivo
            continue
        for number in range(5, len(curved), 9):
            other = straight[min(269, round(float(expected(plain, number)[0])))]
            difference = sum(abs(a - b) for a, b in zip(curved[number], other, strict=True))
            assert difference / len(other) < 3, (name, number)


def test_a_transition_on_ramped_clips_uses_the_curve_past_the_cut(binaries, source, tmp_path):
    rate = FrameRate.NTSC_29_97
    project = project_with(binaries, [(source, 200)], rate=rate, resolution=Resolution(320, 180))
    media_id = project.media[0].media_id
    entry = AddMediaToTimeline(media_id, start=200, duration=90, source_in=Fraction(4))
    execute(project, entry)
    for number in (0, 1):
        clip = project.timeline.tracks[0].clips[number]
        state = plan_ramp(project, clip.clip_id, CURVE[:2], True).applied_to(project.state())
        project.restore(state)
    first, second = project.timeline.tracks[0].clips
    assert first.end == second.start
    execute(project, SetTransition(first.clip_id, Transition(TransitionKind.WIPE, 12)))
    frames = luma(binaries, export(binaries, project, tmp_path / "t.mp4"))
    assert len(frames) == project.timeline.duration
    for number in (first.end - 9, first.end - 6, second.start + 6, second.start + 9):
        wanted, speed = expected(project, number)  # fora ou na borda da janela de 12 quadros
        assert abs(gap(frames[number], wanted)) <= float(speed) + 1.5, number
    # na janela, a limpeza passa pelo centro da imagem no quadro do corte
    for number in range(first.end - 6, first.end + 6):
        if number != first.end:
            clip = first if number < first.end else second
            side = clip.source_at(Fraction(number), rate) * 30
            assert abs(gap(frames[number], side)) <= 5.5, number


@pytest.mark.parametrize(
    "speed", [Fraction(1, 4), Fraction(2, 5), Fraction(1, 2), Fraction(3, 4), Fraction(2)]
)
def test_a_fixed_speed_keeps_the_sound_in_place_even_after_a_cut(binaries, source, tmp_path, speed):
    project = project_with(binaries, [(source, SECONDS * 30)], rate=FrameRate.FPS_30,
                           resolution=Resolution(320, 180))  # fmt: skip
    execute(project, SetSpeed(project.timeline.tracks[0].clips[0].clip_id, speed))
    middle = project.timeline.duration // 2 + 7
    execute(project, SplitClip(project.timeline.tracks[0].clips[0].clip_id, middle))
    total = project.timeline.duration
    samples = sound(binaries, export(binaries, project, tmp_path / "f.mp4"))
    assert abs(len(samples) / 48000 - total / 30) < 0.05
    late = []
    for half in range(1, 2 * SECONDS):
        place = Fraction(half, 2) / speed
        if place > Fraction(total, 30) - Fraction(1, 5):
            continue
        start = round(place * 48000)
        window = samples[start - 7200 : start + 7200]
        loud = next((n for n, v in enumerate(window) if abs(v) > 6000), None)
        assert loud is not None, half
        late.append((loud - 7200) / 48)
    assert len(late) > 10
    assert abs(sum(late) / len(late)) < 15 and max(map(abs, late)) < 45, late
