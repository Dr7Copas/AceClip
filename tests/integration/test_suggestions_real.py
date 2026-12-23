"""Sugestões com vídeos de verdade: o lado do movimento, o arquivo exportado e o impacto."""

from dataclasses import replace
from fractions import Fraction

import pytest
from tests.integration.test_auto_motion_real import white_widths
from tests.integration.test_render_real import binaries, export, make, project_with
from tests.integration.test_silence_cut_real import raw

from app.application.use_cases.auto_motion import punch_moments, video_track_options
from app.application.use_cases.suggestions import (
    apply_transitions,
    cut_windows,
    find_impacts,
    impact_motion,
    impact_window,
    loud_impacts,
    suggest_transitions,
)
from app.domain.movement import HEIGHT, WIDTH, movement
from app.domain.project import FrameRate, Resolution
from app.domain.timeline import Direction, TrackKind, TransitionKind
from app.infrastructure.ffmpeg import FFmpegFrameReader, FFmpegWaveforms

__all__ = ["binaries", "make"]  # fixtures reaproveitadas
pytestmark = pytest.mark.integration
# imagem fixa e sem repetição, bem maior que a tela, vista por uma janela que anda
SCENE = "cellauto=s=80x80:rate=1:seed={}:full=1,scale=2560:2560:flags=bicubic,boxblur=20"
MOVES = {
    Direction.RIGHT: ("1900-mod(t\\,3)*600", "900"),
    Direction.LEFT: ("60+mod(t\\,3)*600", "900"),
    Direction.DOWN: ("900", "2100-mod(t\\,3)*500"),
    Direction.UP: ("900", "60+mod(t\\,3)*500"),
}


def panning(make, name, way, seed=1, seconds=6):
    x, y = MOVES[way] if way else ("900", "900")
    return make(
        name, "-f", "lavfi", "-i", SCENE.format(seed), "-t", str(seconds),
        "-vf", f"tpad=stop_mode=clone:stop_duration={seconds},fps=30,crop=640:360:x={x}:y={y}",
        "-c:v", "libx264", "-preset", "ultrafast", "-g", "250", "-pix_fmt", "yuv420p",
    )  # fmt: skip


def read(binaries, project, windows):
    reader = FFmpegFrameReader(binaries.ffmpeg)
    return {
        w: reader.read(project.media_by_id[w.media_id], w.start_ms / 1000, w.length_ms / 1000,
                       w.rate_milli / 1000)
        for w in windows
    }  # fmt: skip


def two_clips(binaries, *paths):
    return project_with(
        binaries, [(p, 60) for p in paths], rate=FrameRate.FPS_30, resolution=Resolution.HD_720
    )


@pytest.mark.parametrize("way", list(Direction))
def test_suggested_direction_is_the_one_the_picture_and_the_export_follow(
    binaries, make, tmp_path, way
):
    one, two = panning(make, "a.mp4", way), panning(make, "b.mp4", way, seed=7)
    project = two_clips(binaries, one, two)
    # o segundo clipe começa depois do início do arquivo: há sobra para a transição
    track_id = video_track_options(project.timeline)[0][0]

    tracks = tuple(
        replace(t, clips=(t.clips[0], replace(t.clips[1], source_in=Fraction(1, 2))))
        for t in project.timeline.tracks
    )
    project.set_timeline(replace(project.timeline, tracks=tracks))
    frames = read(binaries, project, cut_windows(project, track_id))
    assert all(len(f) >= 11 and len(f[0]) == WIDTH * HEIGHT for f in frames.values())
    (found,) = suggest_transitions(project, track_id, frames).found
    assert (found.kind, found.direction) == (TransitionKind.WHIP, way)
    applied = apply_transitions(project, track_id, [found])
    project.set_timeline(applied.timeline)
    output = export(binaries, project, tmp_path / "saida.mp4")
    data = raw(binaries, output, "-vf", f"scale={WIDTH}:{HEIGHT}:flags=area,format=gray",
               "-f", "rawvideo")  # fmt: skip
    size = WIDTH * HEIGHT
    shown = [data[i : i + size] for i in range(0, len(data), size)]
    assert len(shown) == 120
    half = applied.placed[found.clip_id].duration // 2
    # o chicote do arquivo exportado corre para o mesmo lado da imagem antes e depois dele
    assert movement(shown[60 - half - 12 : 60 - half]).direction is way
    assert movement(shown[60 + half + 1 : 60 + half + 13]).direction is way
    during = movement(shown[60 - half : 60 + half + 1])
    assert during is None or during.direction is way


def test_still_scene_has_no_suggestion(binaries, make):
    project = two_clips(binaries, panning(make, "a.mp4", None), panning(make, "b.mp4", None, 7))
    track_id = video_track_options(project.timeline)[0][0]
    result = suggest_transitions(
        project, track_id, read(binaries, project, cut_windows(project, track_id))
    )
    assert result.found == () and result.unclear == 1


def test_impact_grows_the_picture_on_the_right_frame(binaries, make, tmp_path):
    """Estouro com clarão em 3 s; outro som forte, sem clarão, em 6 s."""
    clip = make(
        "impacto.mkv",
        "-f", "lavfi", "-i",
        "color=c=0x303030:s=640x360:r=30,drawbox=x=240:y=100:w=160:h=160:c=white:t=fill,"
        "drawbox=c=0xE0E0E0:t=fill:enable='between(t,3,3.1)'",
        "-f", "lavfi", "-i",
        "aevalsrc='sin(2*PI*200*t)*if(between(t,3,3.3),0.8,if(between(t,6,6.3),0.12,0.03))':"
        "s=48000",
        "-t", "9", "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
        "-c:a", "pcm_s16le",
    )  # fmt: skip
    project = project_with(
        binaries, [(clip, None)], rate=FrameRate.FPS_30, resolution=Resolution.HD_720
    )
    video, sound = (
        next(t for t in project.timeline.tracks if t.kind is kind)
        for kind in (TrackKind.VIDEO, TrackKind.AUDIO)
    )
    source = project.media[0]
    stream = source.info.audio[0].index
    waves = FFmpegWaveforms(binaries.ffmpeg, tmp_path / "cache")
    levels = {(source.media_id, stream): waves.peaks(source, stream)}
    moments = loud_impacts(project, levels, video.track_id, sound.track_id, 8, 1000)
    windows = [impact_window(project, video.track_id, f) for f, _db in moments]
    impacts = find_impacts(project, video.track_id, moments, 8, read(binaries, project, windows))
    assert [(round(i.frame / 30), i.strong, i.visual) for i in impacts] == [
        (3, True, True), (6, False, False),
    ]  # fmt: skip
    events = [(i.frame, impact_motion(i, 100)) for i in impacts]
    project.set_timeline(punch_moments(project, video.track_id, events, False).timeline)
    output = export(binaries, project, tmp_path / "saida.mp4")
    widths = white_widths(binaries, output, 1280, 720)
    assert widths[60] == pytest.approx(0.25, abs=0.01)
    after_flash = max(widths[94:98])  # o clarão cobre os três primeiros quadros
    peak = max(range(170, 200), key=lambda f: widths[f])
    assert after_flash > 0.27 and abs(peak - 180) <= 1
    assert widths[120] == widths[210] == pytest.approx(0.25, abs=0.01)
