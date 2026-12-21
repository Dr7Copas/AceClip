"""Player real do Qt com o controlador, num vídeo gerado na hora."""

import subprocess

import pytest

from app.application.commands.timeline import AddAudioAtCursor, AddMediaToTimeline, execute
from app.domain.project import AceClipProject, FrameRate
from app.infrastructure.ffmpeg import FFmpegNotFoundError, FFprobeMediaProber, find_ffmpeg
from app.ui.preview import PreviewController, QtPreviewPlayer

pytestmark = [pytest.mark.integration, pytest.mark.ui]


@pytest.fixture(scope="module")
def binaries():
    try:
        return find_ffmpeg().binaries
    except FFmpegNotFoundError as error:
        pytest.skip(f"FFmpeg indisponível: {error}")


def test_real_player_seeks_to_the_cursor_and_releases_file(qtbot, binaries, tmp_path):
    video = tmp_path / "v.mp4"
    subprocess.run(
        [str(binaries.ffmpeg), "-v", "error", "-y", "-f", "lavfi", "-i",
         "testsrc2=size=320x240:rate=30", "-f", "lavfi", "-i", "sine", "-t", "2",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(video)],
        check=True, capture_output=True, timeout=60,
    )  # fmt: skip
    source = FFprobeMediaProber(binaries.ffprobe).probe(video)
    project = AceClipProject.create("P", frame_rate=FrameRate.FPS_30)
    project.add_media(source)
    execute(project, AddMediaToTimeline(source.media_id))
    player = QtPreviewPlayer()
    player._audio.setVolume(0)
    errors = []
    controller = PreviewController(player)
    player.set_error_handler(errors.append)

    controller.set_project(project)
    controller.set_frame(30)
    qtbot.waitUntil(lambda: 900 <= player.position() <= 1100, timeout=10_000)
    controller.clear()

    assert errors == []
    assert player.source() == ""
    video.unlink()  # o arquivo foi solto


def test_real_players_play_video_and_music_together(qtbot, binaries, tmp_path):
    video, song = tmp_path / "v.mp4", tmp_path / "musica.wav"
    subprocess.run(
        [str(binaries.ffmpeg), "-v", "error", "-y", "-f", "lavfi", "-i",
         "testsrc2=size=320x240:rate=30", "-f", "lavfi", "-i", "sine", "-t", "6",
         "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", str(video)],
        check=True, capture_output=True, timeout=60,
    )  # fmt: skip
    subprocess.run(
        [str(binaries.ffmpeg), "-v", "error", "-y", "-f", "lavfi", "-i",
         "sine=f=220:d=8", str(song)],
        check=True, capture_output=True, timeout=60,
    )  # fmt: skip
    prober = FFprobeMediaProber(binaries.ffprobe)
    project = AceClipProject.create("P", frame_rate=FrameRate.FPS_30)
    clip_source, music_source = prober.probe(video), prober.probe(song)
    project.add_media(clip_source)
    project.add_media(music_source)
    execute(project, AddMediaToTimeline(clip_source.media_id))
    execute(project, AddAudioAtCursor(music_source.media_id, 30))  # abre já tocando
    main, extra = QtPreviewPlayer(), QtPreviewPlayer(video=False)
    main._audio.setVolume(0)
    extra._audio.setVolume(0)
    controller = PreviewController(main, extra_player=extra)
    errors = []
    main.set_error_handler(errors.append)

    controller.set_project(project)
    controller.refresh()
    controller.play()
    qtbot.wait(3000)
    position = extra.position()
    frame = controller.frame
    controller.pause()
    assert extra.is_ready() and main.is_ready()
    expected = (frame - 30) * 1000 // 30
    assert abs(position - expected) < 150, (position, expected)
    assert controller._extra.seeks <= 2  # o início e, no máximo, a correção da abertura
    controller.clear()
    assert errors == []
    assert extra.source() == "" and main.source() == ""
    song.unlink()
    video.unlink()  # os dois arquivos foram soltos
