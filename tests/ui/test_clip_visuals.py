from datetime import UTC, datetime
from fractions import Fraction
from pathlib import Path

import pytest
from PySide6.QtGui import QColor, QImage

from app.application.commands.timeline import AddMediaToTimeline, SetVolume, execute
from app.application.task_manager import TaskManager
from app.domain.media import (
    AudioStreamInfo,
    MediaFingerprint,
    MediaInfo,
    MediaSource,
    ThumbnailError,
    VideoStreamInfo,
    new_media_id,
)
from app.domain.project import AceClipProject
from app.ui.tasks import TaskRunner
from app.ui.timeline import TimelinePanel
from app.ui.timeline.geometry import HEADER_WIDTH, RULER_HEIGHT, TRACK_HEIGHT
from app.ui.timeline.visuals import ClipVisuals
from app.ui.timeline.widget import _WAVE, MAX_STRIP_FRAMES

pytestmark = pytest.mark.ui
WAIT_MS = 5000


class Waves:
    def __init__(self):
        self.calls = []
        self.broken = False

    def peaks(self, source, stream_index, check_cancelled=None):
        self.calls.append(stream_index)
        if self.broken:
            raise ThumbnailError("falhou")
        return bytes(range(0, 250, 5)) * 40  # 20 s de picos


class Frames:
    def __init__(self, folder):
        self.folder, self.calls = folder, []

    def thumbnail(self, source, check_cancelled=None):
        return None

    def frame_at(self, source, seconds, check_cancelled=None):
        self.calls.append(seconds)
        image = QImage(16, 9, QImage.Format.Format_RGB32)
        image.fill(0x3366FF)
        path = self.folder / f"{seconds}.png"
        image.save(str(path))
        return path


@pytest.fixture
def manager():
    manager = TaskManager(max_workers=1)
    yield manager
    manager.shutdown(wait=True, timeout=5)


@pytest.fixture
def parts(qtbot, manager, tmp_path):
    waves, frames = Waves(), Frames(tmp_path)
    visuals = ClipVisuals(frames, waves, TaskRunner(manager))
    return visuals, waves, frames


def media():
    return MediaSource(
        new_media_id(),
        Path(r"C:\m\jogo.mp4"),
        MediaFingerprint(1, 1),
        MediaInfo(
            Fraction(20),
            VideoStreamInfo(0, "h264", 1920, 1080),
            (AudioStreamInfo(1, "aac", 48000, 2),),
        ),
    )


def test_requests_once_then_serves_from_memory(qtbot, parts):
    visuals, waves, _frames = parts
    source = media()

    assert visuals.peaks(source, 1) is None
    assert visuals.peaks(source, 1) is None  # já pedido: sem novo pedido
    with qtbot.waitSignal(visuals.changed, timeout=WAIT_MS):
        pass
    assert visuals.peaks(source, 1) is not None and waves.calls == [1]

    visuals.reset()
    assert visuals.peaks(source, 1) is None and visuals.pending_count == 1


def test_failure_is_not_retried(qtbot, parts):
    visuals, waves, _frames = parts
    waves.broken = True
    source = media()
    visuals.peaks(source, 1)
    qtbot.waitUntil(lambda: visuals.pending_count == 0, timeout=WAIT_MS)

    assert visuals.peaks(source, 1) is None and waves.calls == [1]


def wave_pixels(image, row_top):
    color = QColor(_WAVE)
    return sum(
        image.pixelColor(x, y) == color
        for x in range(HEADER_WIDTH, image.width(), 3)
        for y in range(row_top, row_top + TRACK_HEIGHT)
    )


def test_timeline_draws_waveforms_and_a_capped_strip(qtbot, parts):
    visuals, waves, frames = parts
    project = AceClipProject.create("P", clock=lambda: datetime(2026, 12, 19, tzinfo=UTC))
    source = media()
    project.add_media(source)
    execute(project, AddMediaToTimeline(source.media_id))
    audio = next(c for c in project.timeline.clips() if c.kind == "audio")
    panel = TimelinePanel()
    qtbot.addWidget(panel)
    panel.resize(1400, 300)
    panel.show()
    panel.view.set_visuals(visuals)
    panel.show_project(project)
    audio_row = (
        RULER_HEIGHT
        + panel.view.tracks_in_display_order().index(project.timeline.find(audio.clip_id)[0])
        * TRACK_HEIGHT
    )

    panel.view.grab()
    qtbot.waitUntil(lambda: visuals.pending_count == 0 and bool(frames.calls), timeout=WAIT_MS)
    full = wave_pixels(panel.view.grab().toImage(), audio_row)
    execute(project, SetVolume(audio.clip_id, 50))
    panel.view.set_project(project)
    half = wave_pixels(panel.view.grab().toImage(), audio_row)

    assert waves.calls == [1]
    assert 0 < half < full  # a onda aparece e encolhe com o volume
    assert 1 <= len(frames.calls) <= MAX_STRIP_FRAMES
    assert all(float(s).is_integer() for s in frames.calls)  # segundos inteiros (cache)


def test_frames_in_memory_are_capped(qtbot, parts, monkeypatch):
    import app.ui.timeline.visuals as module

    monkeypatch.setattr(module, "MAX_FRAMES", 3)
    visuals, _waves, _frames = parts
    source = media()
    for second in range(5):
        visuals.frame(source, second)
    qtbot.waitUntil(lambda: visuals.pending_count == 0, timeout=WAIT_MS)

    assert [visuals.frame(source, s) is not None for s in range(5)][2:] == [True] * 3
    assert visuals.frame(source, 0) is None  # saiu da memória; é pedido de novo
