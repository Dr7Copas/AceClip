"""Fotos na janela (9.14): importar, escolher a duração, várias de uma vez e o preview."""

from dataclasses import replace

import pytest
from PySide6.QtCore import QSize
from PySide6.QtGui import QColor, QImage, QImageWriter
from tests.integration.test_photos_real import with_exif
from tests.ui.test_main_window import (
    create_project,
    new_requests,
    services,
    settings_choices,
    window,
)
from tests.ui.test_preview import FakePlayer, Now, make_project, media

from app.domain.media import PHOTO_DURATION, MediaInfo, VideoStreamInfo
from app.ui.preview import PreviewController
from app.ui.preview.controller import FAILED, MISSING, PHOTO
from app.ui.preview.photos import fitted_photo

__all__ = ["new_requests", "services", "settings_choices", "window"]


@pytest.fixture
def photos(tmp_path):
    found = []
    for name, color in (("a.jpg", "#c83c3c"), ("b.png", "#3c3cc8")):
        image = QImage(400, 300, QImage.Format.Format_RGB32)
        image.fill(QColor(color))
        assert image.save(str(tmp_path / name))
        found.append(tmp_path / name)
    return found


def bring(qtbot, window, prompts, paths):
    prompts.media_paths.append(paths)
    window.import_media()
    project = window.workspace.document.project
    qtbot.waitUntil(lambda: len(project.media) == len(paths), timeout=5000)
    return project


def test_several_photos_enter_in_order_with_the_chosen_duration(
    qtbot, window, new_requests, prompts, photos
):
    create_project(window, new_requests)
    project = bring(qtbot, window, prompts, photos)
    panel = window.editor_screen.media_panel
    assert panel.media_list.item(0).text() == "a.jpg\nFoto"
    assert "Foto · 4000×3000" in panel.media_list.item(0).toolTip()
    assert panel.photo_row.isHidden()
    panel.media_list.selectAll()
    assert not panel.photo_row.isHidden() and panel.photo_spin.value() == 5
    panel.photo_spin.setValue(2)
    panel.add_button.click()
    rate = project.frame_rate.as_fraction()
    (track,) = project.timeline.tracks
    assert [(c.start, c.duration) for c in track.clips] == [(0, 2 * rate), (2 * rate, 2 * rate)]
    inspector = window.editor_screen.inspector
    inspector.show_clip(project, track.clips[0])
    assert inspector.clip_kind_label.text() == "Foto" and inspector.speed_combo.isHidden()
    window.workspace.undo()
    assert not project.timeline.has_clips and len(project.media) == 2


def test_preview_shows_the_photo_without_the_player(qtbot, window, new_requests, prompts, photos):
    create_project(window, new_requests)
    project = bring(qtbot, window, prompts, photos)
    window.add_many_to_timeline([s.media_id for s in project.media])
    panel = window.editor_screen.preview_panel
    qtbot.waitUntil(lambda: panel.stack.currentWidget() is panel.still_label, timeout=5000)
    assert panel._message == PHOTO
    first = panel.still_label.pixmap().toImage()
    assert abs(first.pixelColor(first.width() // 2, first.height() // 2).red() - 200) < 6
    window.preview.set_frame(project.timeline.duration - 5)

    def second_is_shown():
        shown = panel.still_label.pixmap().toImage()
        return shown.pixelColor(shown.width() // 2, shown.height() // 2).blue() > 190

    qtbot.waitUntil(second_is_shown, timeout=5000)


def test_a_photo_that_does_not_open_says_so(qtbot, window, new_requests, prompts, tmp_path):
    broken = tmp_path / "x.jpg"
    broken.write_bytes(b"nada")
    create_project(window, new_requests)
    project = bring(qtbot, window, prompts, [broken])
    window.add_to_timeline(project.media[0].media_id)
    panel = window.editor_screen.preview_panel
    qtbot.waitUntil(lambda: panel.message_label.text() == FAILED, timeout=5000)
    assert panel.stack.currentWidget() is panel.message_label


def photo_media():
    video = VideoStreamInfo(0, "mjpeg", 400, 300, still=True)
    return replace(media("f.jpg"), info=MediaInfo(PHOTO_DURATION, video))


@pytest.mark.parametrize("same", [True, False])
def test_playing_through_a_photo_leaves_the_player_alone(qapp, same):
    first, photo = media("a.mp4"), photo_media()
    second = first if same else media("b.mp4")
    project = make_project((first, 0, 30), (photo, 30, 30), (second, 60, 30))
    player, now, messages = FakePlayer(), Now(), []
    controller = PreviewController(player, now_ms=now)
    controller.message_changed.connect(messages.append)
    controller.set_project(project)
    controller.play()
    player.calls.clear()
    for ms in range(1010, 1990, 100):
        now.ms = ms
        controller.tick()
        assert messages[-1] == PHOTO and controller.playing
    assert set(player.calls) == {("pause",)}
    now.ms = 2010
    controller.tick()
    assert messages[-1] is None and ("play",) in player.calls
    assert player.named("seek") == [("seek", 0)]
    assert player.named("load") == ([] if same else [("load", "b.mp4")])
    controller.clear()


def test_play_pressed_on_a_photo_and_a_missing_one(qapp):
    photo = photo_media()
    player, now, messages, gone = FakePlayer(), Now(), [], []
    controller = PreviewController(player, lambda media_id: media_id in gone, now_ms=now)
    controller.message_changed.connect(messages.append)
    controller.set_project(make_project((photo, 0, 30)))
    controller.play()
    now.ms = 500
    controller.tick()
    assert controller.frame == 15 and player.calls == [] and messages[-1] == PHOTO
    gone.append(photo.media_id)
    controller.refresh()
    assert messages[-1] == MISSING
    controller.clear()


def test_removing_several_is_one_step_and_one_warning(qtbot, window, new_requests, prompts, photos):
    create_project(window, new_requests)
    project = bring(qtbot, window, prompts, photos)
    panel = window.editor_screen.media_panel
    window.add_to_timeline(project.media[0].media_id)
    panel.media_list.selectAll()
    panel._on_remove_selected()
    assert [s.display_name for s in project.media] == ["a.jpg"]
    assert len(prompts.errors) == 1 and "1 de 2 mídias" in str(prompts.errors[0])
    window.workspace.undo()
    assert len(project.media) == 2


def test_a_photo_does_not_go_over_as_a_video(qtbot, window, new_requests, prompts, photos):
    create_project(window, new_requests)
    project = bring(qtbot, window, prompts, photos)
    assert not window.overlays.add_video_path(photos[0]) and not project.overlays
    assert "Imagem…" in window.editor_screen.overlays_panel.status_label.text()


@pytest.mark.parametrize("canvas", [(640, 360), (360, 640)])
def test_a_turned_photo_fits_the_canvas(tmp_path, canvas):
    image = QImage(3000, 2000, QImage.Format.Format_RGB32)
    image.fill(QColor("white"))
    writer = QImageWriter(str(tmp_path / "f.jpg"))
    assert writer.write(image)
    result = fitted_photo(with_exif(tmp_path / "f.jpg", 6), canvas)  # em pé: 2000×3000
    assert result.size() == QSize(*canvas)
    middle = canvas[1] // 2
    lit = sum(result.pixelColor(x, middle).red() > 200 for x in range(canvas[0]))
    assert abs(lit - min(canvas[0], canvas[1] * 2 / 3)) <= 2
    broken = tmp_path / "ruim.png"
    broken.write_bytes(b"nada")
    assert fitted_photo(broken, canvas) is None
