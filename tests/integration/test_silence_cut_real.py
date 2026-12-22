"""Corta silêncios de gravações geradas e confere no arquivo exportado: cada clarão da
imagem continua junto do seu bip, a contagem de quadros bate e a música não tem buracos."""

import subprocess
from array import array

import pytest
from tests.integration.test_render_real import binaries, export, make, probe, project_with

from app.application.commands.timeline import AddAudioAtCursor, execute
from app.application.use_cases.quick_cut import QuickCutKind, plan_quick_cut, quick_cut_target
from app.application.use_cases.silence_cut import (
    audio_track_options,
    find_silent_ranges,
    level_keys,
    plan_range_cut,
)
from app.domain.project import FrameRate, Resolution
from app.domain.silence import SilenceSettings
from app.infrastructure.ffmpeg import FFmpegWaveforms, FFprobeMediaProber

__all__ = ["binaries", "make"]  # fixtures reaproveitadas
pytestmark = pytest.mark.integration
PERIOD = 2  # um clarão com bip de 0,2 s a cada 2 s
VOICE = f"sine=frequency=1000:sample_rate=48000,volume='lt(mod(t,{PERIOD}),0.2)':eval=frame"
GAME = "sine=frequency=200:sample_rate=48000,volume=0.8"


def flashes(seconds):
    return [
        "-f", "lavfi", "-i", f"color=c=black:size=320x180:rate=30:d={seconds}",
        "-vf", f"drawbox=c=white:t=fill:enable='lt(mod(t,{PERIOD}),0.2)'",
    ]  # fmt: skip


def recording(make, seconds, *, game):
    video, options = flashes(seconds)[:4], flashes(seconds)[4:]
    tracks = [GAME, VOICE] if game else [VOICE]
    inputs, maps = [], ["-map", "0:v"]
    for number, track in enumerate(tracks):
        inputs += ["-f", "lavfi", "-i", track]
        maps += ["-map", f"{number + 1}:a"]
    return make(
        "gravação.mkv", *video, *inputs, *maps, *options, "-t", str(seconds),
        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "pcm_s16le",
    )  # fmt: skip


def cut_silences(binaries, project, tmp_path, name):
    options = {o.name: o.track_id for o in audio_track_options(project.timeline)}
    ids = [options[name]]
    waves = FFmpegWaveforms(binaries.ffmpeg, tmp_path / "cache")
    levels = {
        key: waves.peaks(project.media_by_id[key[0]], key[1])
        for key in level_keys(project.timeline, ids)
    }
    ranges = find_silent_ranges(
        project.timeline, project.frame_rate, levels, ids, SilenceSettings(-35, 500, 100)
    )
    project.restore(plan_range_cut(project, ranges, ids, soften=True).applied_to(project.state()))
    return ranges


def raw(binaries, path, *args):
    command = [str(binaries.ffmpeg), "-v", "error", "-i", str(path), *args, "-"]
    return subprocess.run(command, check=True, capture_output=True, timeout=60).stdout


def flash_times(binaries, path):
    light = raw(binaries, path, "-vf", "scale=1:1,format=gray", "-f", "rawvideo")
    return [i / 30 for i, v in enumerate(light) if v > 128 and (i == 0 or light[i - 1] <= 128)]


def beep_times(binaries, path):
    data = raw(binaries, path, "-af", "highpass=f=700,highpass=f=700,highpass=f=700",
               "-ac", "1", "-ar", "8000", "-f", "s16le")  # fmt: skip
    samples = array("h", data)
    levels = [max(map(abs, samples[i : i + 40])) for i in range(0, len(samples) - 40, 40)]
    limit = max(levels) / 3
    times, last = [], -1.0
    for index, value in enumerate(levels):
        now = index * 0.005
        if value > limit:
            if now - last > 0.1:
                times.append(now)
            last = now
    return times


@pytest.mark.parametrize(("game", "track", "seconds"), [(False, "A1", 60), (True, "A2", 20)])
def test_flash_and_beep_stay_together_after_many_cuts(
    binaries, make, tmp_path, game, track, seconds
):
    source = recording(make, seconds, game=game)
    project = project_with(
        binaries, [(source, seconds * 30)], rate=FrameRate.FPS_30, resolution=Resolution.HD_720
    )
    ranges = cut_silences(binaries, project, tmp_path, track)
    count = seconds // PERIOD  # 30 trechos no 1º caso: passa da divisa entre partes (24)
    assert len(ranges) == count
    assert project.timeline.duration < seconds * 30 * 0.3

    output = export(binaries, project, tmp_path / "saida.mp4")

    streams, _format = probe(binaries, output)
    assert int(streams["video"]["nb_read_frames"]) == project.timeline.duration
    lights, beeps = flash_times(binaries, output), beep_times(binaries, output)
    assert len(lights) == len(beeps) == count
    offsets = [beep - light for light, beep in zip(lights, beeps, strict=True)]
    assert max(map(abs, offsets)) < 0.05, offsets  # menos de um quadro e meio, sem acumular
    assert abs(offsets[-1] - offsets[0]) < 0.034


def test_quick_cut_left_keeps_image_game_and_voice_together(binaries, make, tmp_path):
    """Q no meio do clipe: o arquivo começa no quadro do cursor, com as duas faixas juntas."""
    source = recording(make, 12, game=True)
    project = project_with(
        binaries, [(source, 360)], rate=FrameRate.FPS_30, resolution=Resolution.HD_720
    )
    clip = quick_cut_target(project.timeline, 45, None)
    cut = plan_quick_cut(project, clip.clip_id, QuickCutKind.LEFT, 45)  # 1,5 s
    project.restore(cut.change(project.state()))
    output = export(binaries, project, tmp_path / "saida.mp4")
    streams, _format = probe(binaries, output)
    assert int(streams["video"]["nb_read_frames"]) == 315
    lights, beeps = flash_times(binaries, output), beep_times(binaries, output)
    assert lights == pytest.approx([0.5, 2.5, 4.5, 6.5, 8.5], abs=0.001)
    assert beeps == pytest.approx(lights, abs=0.05)


def test_music_under_the_cuts_has_no_holes(binaries, make, tmp_path):
    source = recording(make, 12, game=False)
    music = make("musica.wav", "-f", "lavfi", "-i", "sine=frequency=300:sample_rate=48000",
                 "-t", "12")  # fmt: skip
    project = project_with(
        binaries, [(source, 360)], rate=FrameRate.FPS_30, resolution=Resolution.HD_720
    )
    song = FFprobeMediaProber(binaries.ffprobe).probe(music)
    project.add_media(song)
    execute(project, AddAudioAtCursor(song.media_id, 0))
    cut_silences(binaries, project, tmp_path, "A1")
    output = export(binaries, project, tmp_path / "saida.mp4")
    samples = array("h", raw(binaries, output, "-af", "lowpass=f=400", "-ac", "1", "-ar", "8000",
                             "-f", "s16le"))  # fmt: skip
    seconds = project.timeline.duration / 30
    body = samples[800 : round((seconds - 0.1) * 8000)]
    levels = [max(map(abs, body[i : i + 80])) for i in range(0, len(body) - 80, 80)]
    assert min(levels) > 0.5 * sorted(levels)[len(levels) // 2]
