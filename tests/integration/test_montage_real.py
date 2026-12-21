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
