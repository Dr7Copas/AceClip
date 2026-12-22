"""Fotos na janela (9.14): importar, escolher a duração, várias de uma vez e o preview."""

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

from app.ui.preview.controller import PHOTO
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
