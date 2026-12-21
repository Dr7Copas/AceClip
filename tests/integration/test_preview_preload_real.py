"""Preview com reserva e players reais: numa montagem cortada a cada meio segundo, a imagem
troca no corte (sem os ~140 ms de abrir o arquivo) e os dois arquivos são soltos no fim."""

import subprocess
import time
from fractions import Fraction

import pytest
from tests.integration.test_preview_player_real import binaries

from app.application.commands.timeline import AddMediaToTimeline, execute
from app.domain.project import AceClipProject, FrameRate
from app.infrastructure.ffmpeg import FFprobeMediaProber
from app.ui.preview import PreviewController, QtPreviewPlayer
from app.ui.preview.video_lane import VideoLane

__all__ = ["binaries"]

pytestmark = [pytest.mark.integration, pytest.mark.ui]
COLORS = ("red", "lime", "blue")
CUTS = 12


def classify(pixel):
    channels = (pixel.red(), pixel.green(), pixel.blue())
    return COLORS[channels.index(max(channels))] if max(channels) > 150 else None


def shown_by(lane, widget):
    """O quadro do player que está por cima na pilha. Os testes rodam sem tela (offscreen):
    a cor na tela de verdade foi conferida à parte, numa janela real do Windows."""
    active = lane._active.video_widget()
    if widget.layout().currentWidget() is not active:
        return None  # trocou de player, mas o widget dele não subiu
    frame = lane._active.video_widget().videoSink().videoFrame()
    if not frame.isValid():
        return None
    image = frame.toImage()
    return classify(image.pixelColor(image.width() // 2, image.height() // 2))


def test_cuts_show_the_next_file_on_time_and_release_both(qtbot, binaries, tmp_path):
    probe = FFprobeMediaProber(binaries.ffprobe).probe
    sources = []
    for color in COLORS:
        path = tmp_path / f"{color}.mp4"
        subprocess.run(
            [str(binaries.ffmpeg), "-v", "error", "-y", "-f", "lavfi", "-i",
             f"color={color}:s=320x180:r=30:d=6", "-c:v", "libx264", "-pix_fmt", "yuv420p",
             str(path)],
            check=True, capture_output=True, timeout=60,
        )  # fmt: skip
        sources.append(probe(path))
    project = AceClipProject.create("P", frame_rate=FrameRate.FPS_30)
    for source in sources:
        project.add_media(source)
    for k in range(CUTS):
        cut = AddMediaToTimeline(
            sources[k % 3].media_id, start=15 * k, source_in=Fraction(1 + k % 4), duration=15
        )
        execute(project, cut)
    lane = VideoLane(QtPreviewPlayer(), QtPreviewPlayer())
    widget = lane.video_widget()
    widget.resize(320, 180)
    widget.show()
    qtbot.addWidget(widget)
    errors = []
    controller = PreviewController(lane)
    lane.set_error_handler(errors.append)
    controller.set_project(project)
    controller.refresh()
    qtbot.wait(800)
    controller.play()
    began = time.perf_counter()
    late = {}
    while time.perf_counter() - began < CUTS * 0.5 + 0.3:
        qtbot.wait(3)
        now = (time.perf_counter() - began) * 1000
        shown = shown_by(lane, widget)
        for k in range(1, CUTS):
            if k not in late and now >= k * 500 - 40 and shown == COLORS[k % 3]:
                late[k] = now - k * 500
    controller.clear()

    assert errors == []
    assert sorted(late) == list(range(1, CUTS))  # todo corte apareceu
    delays = sorted(late.values())
    assert delays[len(delays) // 2] < 70, delays  # antes: ~110–170 ms por corte
    for source in sources:
        source.path.unlink()  # os dois players soltaram os arquivos
