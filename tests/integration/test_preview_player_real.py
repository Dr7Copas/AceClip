"""Player real do Qt com o controlador, num vídeo gerado na hora."""

import subprocess

import pytest

from app.application.commands.timeline import AddMediaToTimeline, execute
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
