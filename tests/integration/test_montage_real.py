"""Montagem nas batidas de ponta a ponta: música sintética analisada pelo FFmpeg real,
clipes de cor sólida, exportação e conferência de que a imagem troca nas batidas."""

import pytest
from tests.integration.test_music_analysis_real import kicks
from tests.integration.test_render_parts_real import gray_means
from tests.integration.test_render_real import binaries, export, make

from app.application.commands.timeline import AddAudioAtCursor, execute
from app.application.use_cases import MontageRequest, montage_clips, plan_montage
from app.domain.project import AceClipProject, FrameRate, Resolution
from app.infrastructure.ffmpeg import FFmpegMusicAnalyzer, FFprobeMediaProber

__all__ = ["binaries", "make"]

pytestmark = pytest.mark.integration
GRAYS = ("black", "gray", "white")


def test_montage_changes_picture_on_the_analyzed_beats(binaries, make, tmp_path):
    song_path = tmp_path / "batidas.wav"
    true_beats = kicks(song_path, bpm=100, seconds=12.0)
    probe = FFprobeMediaProber(binaries.ffprobe).probe
    project = AceClipProject.create("P", frame_rate=FrameRate.FPS_30, resolution=Resolution.HD_720)
    song = probe(song_path)
    project.add_media(song)
    for color in GRAYS:
        clip = make(f"{color}.mp4", "-f", "lavfi", "-i", f"color={color}:s=160x90:d=8:r=30",
                    "-f", "lavfi", "-i", "sine=f=1000:d=8", "-c:v", "libx264",
                    "-pix_fmt", "yuv420p", "-c:a", "aac")  # fmt: skip
        project.add_media(probe(clip))
    music = FFmpegMusicAnalyzer(binaries.ffmpeg, tmp_path / "cache").analyze(song)
    execute(project, AddAudioAtCursor(song.media_id, 0))

    request = MontageRequest(song.media_id, montage_clips(project, song.media_id), 1)
    plan = plan_montage(project, request, {song.media_id: music})
    execute(project, plan.command)
    output = export(binaries, project, tmp_path / "montagem.mp4")

    means = gray_means(binaries, output)
    shots = plan.command.shots
    assert len(shots) >= 15 and not plan.repeated
    for shot in shots[1:]:
        cut = shot.start
        assert min(abs(cut - t * 30) for t in true_beats) <= 1.5  # cortou numa batida real
        assert abs(means[cut] - means[cut - 1]) > 40  # a imagem troca exatamente ali
        inside = means[shot.start + 1 : shot.end - 1]
        assert max(inside) - min(inside) < 8  # e não no meio do corte


BOXES = ("white", "gray", "0x404040")


def test_impact_style_pulses_on_beats_and_fades_on_strong_ones(binaries, make, tmp_path):
    from app.domain.music import MontageStyle

    song_path = tmp_path / "batidas.wav"
    kicks(song_path, bpm=100, seconds=12.0)
    probe = FFprobeMediaProber(binaries.ffprobe).probe
    project = AceClipProject.create("P", frame_rate=FrameRate.FPS_30, resolution=Resolution.HD_720)
    song = probe(song_path)
    project.add_media(song)
    for number, box in enumerate(BOXES):
        clip = make(f"caixa{number}.mp4", "-f", "lavfi", "-i",
                    f"color=black:s=320x180:d=8:r=30,drawbox=x=110:y=60:w=100:h=60:c={box}:t=fill",
                    "-c:v", "libx264", "-pix_fmt", "yuv420p")  # fmt: skip
        project.add_media(probe(clip))
    music = FFmpegMusicAnalyzer(binaries.ffmpeg, tmp_path / "cache").analyze(song)
    execute(project, AddAudioAtCursor(song.media_id, 0))
    request = MontageRequest(song.media_id, montage_clips(project, song.media_id), 2,
                             style=MontageStyle.IMPACT)  # fmt: skip
    plan = plan_montage(project, request, {song.media_id: music})
    execute(project, plan.command)
    faded = {c.end for t in project.timeline.tracks for c in t.clips if c.transition_out}
    assert faded and not plan.no_strength
    means = gray_means(binaries, export(binaries, project, tmp_path / "impacto.mp4"))

    shots = plan.command.shots
    for shot in shots[1:]:
        cut = shot.start
        if cut in faded:  # fade: quadros com valores entre os dois clipes
            a, b = means[cut - 4], means[cut + 3]
            middle = means[cut - 1]
            assert min(a, b) + 1 < middle < max(a, b) - 1, (cut, a, middle, b)
        else:
            assert abs(means[cut] - means[cut - 1]) > 3  # troca num quadro só
        if cut not in faded and shot.frames >= 12:
            assert means[cut] > means[cut + 7] * 1.05  # zoom no pico da batida, depois volta
