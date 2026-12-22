"""Zoom e tremida conferidos nos quadros exportados: tamanho no corte, volta ao normal, nenhuma
borda preta, som forte no quadro certo e o quadro pausado igual ao da exportação."""

import subprocess
from fractions import Fraction

import pytest
from tests.integration.test_render_real import binaries, export, make, probe, project_with
from tests.integration.test_silence_cut_real import raw

from app.application.commands.timeline import (
    SetFraming,
    SetSpeed,
    SetTransition,
    SplitClip,
    execute,
)
from app.application.use_cases import build_still_plan
from app.application.use_cases.auto_motion import (
    MotionPlan,
    plan_auto_motion,
    video_track_options,
)
from app.application.use_cases.silence_cut import level_keys
from app.domain.motion import MotionSettings
from app.domain.project import FrameRate, Resolution
from app.domain.timeline import TrackKind, Transition, TransitionKind
from app.infrastructure.ffmpeg import FFmpegRenderer, FFmpegWaveforms

__all__ = ["binaries", "make"]  # fixtures reaproveitadas
pytestmark = pytest.mark.integration
SIZES = {Resolution.HD_720: (1280, 720), Resolution.VERTICAL_FULL_HD: (1080, 1920)}


def picture(make, source, seconds, *sound):
    return make(
        "imagem.mkv", "-f", "lavfi", "-i", source, *sound, "-t", str(seconds),
        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "pcm_s16le",
    )  # fmt: skip


def project_of(binaries, path, frames, resolution=Resolution.HD_720):
    return project_with(binaries, [(path, frames)], rate=FrameRate.FPS_30, resolution=resolution)


def videos(project):
    return next(t for t in project.timeline.tracks if t.kind is TrackKind.VIDEO).clips


def apply(binaries, project, tmp_path, *, loud=False, **choices):
    sound = next((t for t in project.timeline.tracks if t.kind is TrackKind.AUDIO), None)
    levels = {}
    if loud:
        waves = FFmpegWaveforms(binaries.ffmpeg, tmp_path / "cache")
        for media_id, stream in level_keys(project.timeline, {sound.track_id}):
            levels[(media_id, stream)] = waves.peaks(project.media_by_id[media_id], stream)
        choices["loud_track_id"] = sound.track_id
    track_id = video_track_options(project.timeline)[0][0]
    result = plan_auto_motion(project, levels, MotionPlan(track_id, **choices))
    project.set_timeline(result.timeline)
    return result


def white_widths(binaries, path, width, height):
    """Largura (em partes da tela) do quadrado branco no meio de cada quadro."""
    data = raw(binaries, path, "-vf", f"crop={width}:2:0:{height // 2},format=gray",
               "-f", "rawvideo")  # fmt: skip
    row = width * 2
    return [sum(v > 128 for v in data[i : i + width]) / width for i in range(0, len(data), row)]


def darkest_edges(binaries, path, width, height):
    """O ponto mais escuro das quatro bordas de cada quadro (fonte branca: preto = borda)."""
    data = raw(binaries, path, "-vf", "format=gray", "-f", "rawvideo")
    size = width * height
    result = []
    for start in range(0, len(data), size):
        frame = data[start : start + size]
        result.append(min(min(frame[:width]), min(frame[-width:]), min(frame[::width]),
                          min(frame[width - 1 :: width])))  # fmt: skip
    return result


BOX = "color=c=black:s=640x360:r=30,drawbox=x=240:y=100:w=160:h=160:c=white:t=fill"  # 25%


def test_the_cut_opens_bigger_and_the_image_returns(binaries, make, tmp_path):
    project = project_of(binaries, picture(make, BOX, 3), 90)
    execute(project, SplitClip(videos(project)[0].clip_id, 45))
    result = apply(binaries, project, tmp_path, motion=MotionSettings(40))
    assert result.cuts == 1
    output = export(binaries, project, tmp_path / "saida.mp4")
    widths = white_widths(binaries, output, 1280, 720)
    assert len(widths) == 90
    assert widths[:45] == pytest.approx([0.25] * 45, abs=0.005)  # antes do corte, nada muda
    assert widths[45] == pytest.approx(0.35, abs=0.005)
    assert widths[45:60] == sorted(widths[45:60], reverse=True)
    assert widths[60:] == pytest.approx([0.25] * 30, abs=0.005)


@pytest.mark.parametrize(
    ("resolution", "zoom", "focus"),
    [
        (Resolution.HD_720, 100, 500),
        (Resolution.HD_720, 200, 250),  # encostada na borda esquerda
        (Resolution.VERTICAL_FULL_HD, 317, 500),
    ],
)
def test_shaking_shows_no_black_border(binaries, make, tmp_path, resolution, zoom, focus):
    source = picture(make, "color=c=white:s=640x360:r=30", 1.5)
    project = project_of(binaries, source, 45, resolution)
    execute(project, SetFraming(videos(project)[0].clip_id, zoom, focus, 500))
    execute(project, SplitClip(videos(project)[0].clip_id, 10))
    apply(binaries, project, tmp_path, motion=MotionSettings(0, 10, 1000))
    clip = videos(project)[1]
    assert len({key.value for key in clip.focus_x.keyframes}) > 5
    output = export(binaries, project, tmp_path / "saida.mp4")
    assert min(darkest_edges(binaries, output, *SIZES[resolution])) > 200


def test_loud_sounds_land_on_their_frames_with_speed_and_many_keyframes(binaries, make, tmp_path):
    sound = ["-f", "lavfi", "-i", "sine=frequency=500:sample_rate=48000,"
             "volume='if(lt(mod(t,2),0.3),4,1)':eval=frame"]  # fmt: skip
    project = project_of(binaries, picture(make, BOX, 160, *sound), 4800)
    execute(project, SplitClip(videos(project)[0].clip_id, 90))
    execute(project, SetSpeed(videos(project)[1].clip_id, Fraction(2)))
    motion = MotionSettings(40, 2, 400)
    result = apply(
        binaries, project, tmp_path, loud=True, on_cuts=False, interval_ms=500, motion=motion
    )
    assert result.loud > 75
    assert len(videos(project)[1].zoom.keyframes) > 400
    output = export(binaries, project, tmp_path / "saida.mp4")
    streams, _format = probe(binaries, output)
    assert int(streams["video"]["nb_read_frames"]) == project.timeline.duration
    widths = white_widths(binaries, output, 1280, 720)
    # sons a cada 2 s do arquivo: de 4 s em diante, a 2x, um a cada segundo da tela
    for second in range(0, 70):
        frame = 90 + 15 + second * 30
        assert max(widths[frame - 1 : frame + 3]) > 0.33, second
        assert widths[frame - 4] == pytest.approx(0.25, abs=0.005), second
        assert widths[frame + 14] == pytest.approx(0.25, abs=0.005), second


def test_paused_frame_and_transition_match_the_export(binaries, make, tmp_path):
    project = project_of(binaries, picture(make, "testsrc2=s=640x360:r=30", 4), 120)
    execute(project, SplitClip(videos(project)[0].clip_id, 60))
    left = videos(project)[0].clip_id
    execute(project, SetTransition(left, Transition(TransitionKind.FADE, 10)))
    apply(binaries, project, tmp_path, motion=MotionSettings(30, 8, 800))
    output = export(binaries, project, tmp_path / "saida.mp4")
    streams, _format = probe(binaries, output)
    assert int(streams["video"]["nb_read_frames"]) == 120
    renderer = FFmpegRenderer(binaries.ffmpeg)

    def pixels(path, chosen):
        return subprocess.run(
            [str(binaries.ffmpeg), "-v", "error", "-i", str(path), "-vf",
             f"{chosen}scale=160:90:flags=area,format=gray", "-frames:v", "1",
             "-f", "rawvideo", "-"],
            check=True, capture_output=True,
        ).stdout  # fmt: skip

    def difference(a, b):
        return sum(abs(x - y) for x, y in zip(a, b, strict=True)) / len(a)

    for frame in (62, 68, 73):  # na transição e na tremida
        still = renderer.render_still(build_still_plan(project, frame), tmp_path / "quadros")
        same = difference(pixels(still, ""), pixels(output, f"select=eq(n\\,{frame}),"))
        other = difference(pixels(still, ""), pixels(output, f"select=eq(n\\,{frame + 5}),"))
        assert same < 4 and same < other
