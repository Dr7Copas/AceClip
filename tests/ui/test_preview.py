from datetime import UTC, datetime
from fractions import Fraction
from pathlib import Path

import pytest
from PySide6.QtWidgets import QWidget

from app.application.commands.timeline import AddMediaToTimeline, SetSpeed, execute
from app.domain.media import (
    AudioStreamInfo,
    MediaFingerprint,
    MediaInfo,
    MediaSource,
    VideoStreamInfo,
    new_media_id,
)
from app.domain.project import AceClipProject, FrameRate
from app.ui.preview import PreviewController, PreviewPanel
from app.ui.preview.controller import AUDIO_ONLY, FAILED, MISSING

pytestmark = pytest.mark.ui


class FakePlayer:
    """Registra as chamadas; a posição só muda quando o teste manda."""

    def __init__(self):
        self.calls = []
        self.current = 0
        self.widget = None

    def set_error_handler(self, handler):
        self.error = handler

    def set_picture_handler(self, handler):
        self.picture_handler = handler

    def video_widget(self):
        self.widget = self.widget or QWidget()
        return self.widget

    def load(self, path):
        self.calls.append(("load", path.name))

    def seek(self, milliseconds):
        self.current = milliseconds
        self.calls.append(("seek", milliseconds))

    def set_audio_track(self, track):
        self.calls.append(("track", track))

    def set_volume(self, level):
        self.calls.append(("volume", level))

    def set_rate(self, rate):
        self.calls.append(("rate", rate))

    def play(self):
        self.calls.append(("play",))

    def pause(self):
        self.calls.append(("pause",))

    def position(self):
        return self.current

    def is_ready(self):
        return True

    def unload(self):
        self.calls.append(("unload",))

    def named(self, name):
        return [call for call in self.calls if call[0] == name]


class Now:
    ms = 0

    def __call__(self):
        return self.ms


def media(name, *, video=True):
    return MediaSource(
        new_media_id(),
        Path(rf"C:\m\{name}"),
        MediaFingerprint(1, 1),
        MediaInfo(
            Fraction(10),
            VideoStreamInfo(0, "h264", 320, 240) if video else None,
            (AudioStreamInfo(1, "aac", 48000, 2),),
        ),
    )


def make_project(*placements, rate=FrameRate.FPS_30):
    """``placements``: (media, start, duration)."""
    project = AceClipProject.create(
        "P", frame_rate=rate, clock=lambda: datetime(2026, 12, 14, tzinfo=UTC)
    )
    for source, start, duration in placements:
        if source.media_id not in project.media_by_id:
            project.add_media(source)
        execute(project, AddMediaToTimeline(source.media_id, start=start, duration=duration))
    return project


@pytest.fixture
def player():
    return FakePlayer()


@pytest.fixture
def now():
    return Now()


@pytest.fixture
def controller(qapp, player, now):
    controller = PreviewController(player, now_ms=now)
    yield controller
    controller.clear()


@pytest.fixture
def messages(controller):
    seen = []
    controller.message_changed.connect(seen.append)
    return seen


def test_paused_cursor_moves_seek_once_after_debounce(qtbot, controller, player):
    controller.set_project(make_project((media("a.mp4"), 0, 300)))
    qtbot.waitUntil(lambda: bool(player.named("seek")), timeout=2000)
    player.calls.clear()

    for frame in (10, 20, 60):
        controller.set_frame(frame)
    qtbot.waitUntil(lambda: bool(player.named("seek")), timeout=2000)

    assert player.named("seek") == [("seek", 2000)]
    assert player.named("load") == []


def test_playing_advances_cursor_and_switches_files(controller, player, now, messages):
    first, second = media("a.mp4"), media("b.mp4")
    controller.set_project(make_project((first, 0, 30), (second, 60, 30)))
    frames = []
    controller.frame_changed.connect(frames.append)

    controller.play()
    assert player.named("load") == [("load", "a.mp4")]
    assert player.named("play")

    now.ms = 500
    controller.tick()
    assert frames[-1] == 15
    assert player.named("seek") == [("seek", 0)]  # sem reposicionar a cada tique

    now.ms = 1500  # vazio entre os clipes
    controller.tick()
    assert messages[-1] == ""
    assert player.calls[-1] == ("pause",)

    player.calls.clear()
    now.ms = 2100
    controller.tick()
    assert player.named("load") == [("load", "b.mp4")]
    assert player.named("seek") == [("seek", 100)]
    assert messages[-1] is None

    now.ms = 9000
    controller.tick()
    assert frames[-1] == 90
    assert not controller.playing


def test_drift_is_corrected_with_cooldown(controller, player, now):
    controller.set_project(make_project((media("a.mp4"), 0, 300)))
    controller.play()
    player.calls.clear()

    player.current, now.ms = 0, 500  # atrasado, mas ainda no intervalo entre correções
    controller.tick()
    assert player.named("seek") == []

    now.ms = 1000
    controller.tick()
    assert player.named("seek") == [("seek", 1000)]


def test_play_at_end_restarts_and_toggle_pauses(controller, player):
    controller.set_project(make_project((media("a.mp4"), 0, 30)))
    controller.set_frame(30)

    controller.toggle()
    assert controller.frame == 0 and controller.playing

    controller.toggle()
    assert not controller.playing
    assert player.calls[-1] == ("pause",)


def test_missing_and_audio_only_show_a_message(qapp, player, now):
    source, music = media("sumiu.mp4"), media("m.mp3", video=False)
    missing = {source.media_id}
    controller = PreviewController(player, lambda media_id: media_id in missing, now_ms=now)
    seen = []
    controller.message_changed.connect(seen.append)
    controller.set_project(make_project((source, 0, 30), (music, 30, 30)))

    controller.refresh()
    assert seen[-1] == MISSING and player.named("load") == []

    controller.frame = 40
    controller.refresh()
    assert seen[-1] == AUDIO_ONLY and player.named("load") == [("load", "m.mp3")]
    controller.clear()


def test_clear_releases_the_file_and_stops(controller, player):
    project = make_project((media("a.mp4"), 0, 30))
    controller.set_project(project)
    controller.play()

    controller.set_project(None)

    assert not controller.playing
    assert player.calls[-1] == ("unload",)
    assert controller.frame == 0


def test_panel_messages_and_button(qtbot):
    panel = PreviewPanel()
    qtbot.addWidget(panel)
    video = QWidget()
    panel.set_video_widget(video)

    panel.show_message(None)
    assert panel.stack.currentWidget() is video
    panel.show_message(MISSING)
    assert panel.stack.currentWidget() is panel.message_label
    assert panel.message_label.text() == MISSING
    panel.set_playing(True)
    assert panel.play_button.accessibleName() == "Pausar" and not panel.play_button.text()


def test_nothing_reloads_after_clear(controller, player):
    controller.set_project(make_project((media("a.mp4"), 0, 30)))
    controller.clear()
    player.calls.clear()

    controller.refresh()

    assert player.named("load") == []


def test_player_error_shows_message_and_is_logged(controller, player, messages, caplog):
    controller.set_project(make_project((media("a.mp4"), 0, 30)))
    controller.refresh()

    player.error("codec não suportado")
    controller.refresh()

    assert messages[-1] == FAILED
    assert "codec não suportado" in caplog.text


def test_speed_sets_the_player_rate_and_drift_limit(controller, player, now):
    source = media("a.mp4")
    project = make_project((source, 0, 240))  # 120 quadros (4 s) depois de acelerar
    execute(project, SetSpeed(next(project.timeline.clips()).clip_id, Fraction(2)))
    controller.set_project(project)

    controller.play()
    assert ("rate", 2.0) in player.calls
    player.calls.clear()

    now.ms = 1000  # arquivo esperado em 2000 ms; 400 ms de atraso = 200 ms de tela
    player.current = 1600
    controller.tick()
    assert player.named("seek") == []
    now.ms = 2000
    player.current = 2000  # esperado 4000
    controller.tick()
    assert player.named("seek") == [("seek", 4000)]
