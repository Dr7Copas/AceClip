"""Arrastar e soltar: da aba Mídia e da Biblioteca para a timeline, e do Windows para a janela.
Os eventos são os do Qt, entregues ao widget como o sistema entregaria."""

import gc

import pytest
from PySide6.QtCore import QMimeData, QPointF, Qt, QUrl
from PySide6.QtGui import QDragEnterEvent, QDragMoveEvent, QDropEvent
from PySide6.QtWidgets import QApplication
from tests.ui.test_library_ui import SoundProber, library
from tests.ui.test_main_window import (
    WAIT_MS,
    create_project,
    new_requests,
    services,
    settings_choices,
    window,
)

from app.domain.timeline import TrackKind
from app.ui.drag_items import LIBRARY_MIME, MEDIA_MIME, dragged_ids
from app.ui.drops import NO_PROJECT
from app.ui.timeline.geometry import RULER_HEIGHT, TRACK_HEIGHT
from app.ui.transitions.finder import NO_CUT

pytestmark = pytest.mark.ui
__all__ = ["library", "new_requests", "services", "settings_choices", "window"]
COPY, LEFT = Qt.DropAction.CopyAction, Qt.MouseButton.LeftButton
NONE, ALT = Qt.KeyboardModifier.NoModifier, Qt.KeyboardModifier.AltModifier


@pytest.fixture
def prober():
    return SoundProber()


@pytest.fixture
def editor(window, new_requests, tmp_path, qtbot):
    """Projeto com dois vídeos importados e nada na timeline."""
    create_project(window, new_requests)
    for name in ("um.mp4", "dois.mp4", "tiro.wav"):
        (tmp_path / name).write_bytes(b"x")
    window.import_paths([tmp_path / "um.mp4", tmp_path / "dois.mp4"])
    project = window.workspace.document.project
    qtbot.waitUntil(lambda: len(project.media) == 2, timeout=WAIT_MS)
    qtbot.waitUntil(lambda: window.importing.can_import, timeout=WAIT_MS)
    return window


def drag(widget, data, x=5, y=5, modifiers=NONE):
    """Entra, anda e solta; devolve se o widget aceitou."""
    point = QPointF(x, y)
    enter = QDragEnterEvent(point.toPoint(), COPY, data, LEFT, modifiers)
    QApplication.sendEvent(widget, enter)
    move = QDragMoveEvent(point.toPoint(), COPY, data, LEFT, modifiers)
    QApplication.sendEvent(widget, move)
    if not move.isAccepted():
        return False
    drop = QDropEvent(point, COPY, data, LEFT, modifiers)
    QApplication.sendEvent(widget, drop)
    QApplication.processEvents()
    return drop.isAccepted()


def files(*paths):
    data = QMimeData()
    data.setUrls([QUrl.fromLocalFile(str(p)) for p in paths])
    return data


def view_of(window):
    return window.editor_screen.timeline_panel.view


def clips(window, kind=TrackKind.VIDEO):
    timeline = window.workspace.document.project.timeline
    return [(c.start, c.end) for t in timeline.tracks if t.kind is kind for c in t.clips]


def picked(window, *rows):
    lst = window.editor_screen.media_panel.media_list
    lst.clearSelection()
    for row in rows:
        lst.item(row).setSelected(True)
    return lst.mimeData(lst.selectedItems())


def test_media_lands_under_the_mouse_and_never_on_top_of_another(editor, qtbot):
    view = view_of(editor)
    x = view.geometry_model.x_of(200)
    assert drag(view, picked(editor, 0), x, RULER_HEIGHT + 10, ALT)
    ((start, end),) = clips(editor)
    assert start == view.geometry_model.frame_at(x)
    assert clips(editor, TrackKind.AUDIO)[0] == (start, end)  # o som vai junto
    # soltar em cima do primeiro: entra logo depois dele
    assert drag(view, picked(editor, 1), view.geometry_model.x_of(start + 5), RULER_HEIGHT + 10)
    assert clips(editor)[1][0] == end
    editor.workspace.undo()
    editor.workspace.undo()  # uma soltura, um passo
    assert clips(editor) == []


def test_two_media_enter_in_order_in_one_step_and_the_preview_changes_nothing(editor):
    view = view_of(editor)
    data = picked(editor, 0, 1)
    enter = QDragEnterEvent(QPointF(120, 40).toPoint(), COPY, data, LEFT, NONE)
    QApplication.sendEvent(view, enter)
    assert view._preview is not None and clips(editor) == []  # só o desenho
    assert drag(view, data, view.geometry_model.x_of(0), RULER_HEIGHT + 10)
    first, second = clips(editor)
    assert first[0] == 0 and second[0] == first[1] and view._preview is None
    editor.workspace.undo()
    assert clips(editor) == []


def test_a_locked_track_refuses_with_a_reason(editor, prompts):
    view = view_of(editor)
    drag(view, picked(editor, 0), view.geometry_model.x_of(0), RULER_HEIGHT + 10)
    before = clips(editor)
    track = editor.workspace.document.project.timeline.tracks[0]
    from app.application.commands.timeline import SetTrackFlags

    editor.workspace.run_timeline(SetTrackFlags(track.track_id, locked=True))
    drag(view, picked(editor, 1), view.geometry_model.x_of(900), RULER_HEIGHT + 10)
    assert clips(editor) == before and "travada" in str(prompts.errors[-1])


def test_windows_files_are_imported_or_also_placed(editor, tmp_path, qtbot):
    project = editor.workspace.document.project
    (tmp_path / "tres.mp4").write_bytes(b"x")
    assert drag(editor, files(tmp_path / "tres.mp4"))  # fora da timeline: só a aba Mídia
    qtbot.waitUntil(lambda: len(project.media) == 3, timeout=WAIT_MS)
    assert clips(editor) == []
    qtbot.waitUntil(lambda: editor.importing.can_import, timeout=WAIT_MS)
    view = view_of(editor)
    assert drag(view, files(tmp_path / "um.mp4"), view.geometry_model.x_of(60), 40, ALT)
    qtbot.waitUntil(lambda: len(clips(editor)) == 1, timeout=WAIT_MS)
    assert len(project.media) == 3  # já estava no projeto: não duplica
    assert not drag(editor, files(tmp_path))  # pasta não
    assert not drag(editor, QMimeData())


def test_dropping_without_a_project_opens_one_or_explains(window, prompts, tmp_path, monkeypatch):
    (tmp_path / "v.mp4").write_bytes(b"x")
    (tmp_path / "p.aceclip").write_bytes(b"{}")
    drag(window, files(tmp_path / "v.mp4"))
    assert NO_PROJECT in str(prompts.errors[-1])
    opened = []
    monkeypatch.setattr(window.io, "open", opened.append)
    drag(window, files(tmp_path / "p.aceclip"))
    assert opened == [tmp_path / "p.aceclip"]


def test_library_sound_lands_where_it_is_dropped(editor, library, qtbot):
    view = view_of(editor)
    drag(view, picked(editor, 0), view.geometry_model.x_of(0), RULER_HEIGHT + 10)
    before = clips(editor, TrackKind.AUDIO)
    lst = editor.editor_screen.library_panel.list
    lst.setCurrentRow(0)
    data = lst.mimeData(lst.selectedItems())
    assert drag(view, data, view.geometry_model.x_of(70), RULER_HEIGHT + 3 * TRACK_HEIGHT, ALT)
    qtbot.waitUntil(lambda: len(clips(editor, TrackKind.AUDIO)) == len(before) + 1, timeout=WAIT_MS)
    (new,) = set(clips(editor, TrackKind.AUDIO)) - set(before)
    assert abs(new[0] - 70) <= 2


def test_fonts_and_items_without_a_project_do_not_leave_the_list(window, library):
    assert window.editor_screen.library_panel._dragged() == []


def test_transitions_button_finds_the_cut_or_says_what_is_missing(editor):
    panel, view = editor.editor_screen.timeline_panel, view_of(editor)
    assert not panel.transitions_button.isEnabled()
    drag(view, picked(editor, 0), view.geometry_model.x_of(0), RULER_HEIGHT + 10)
    panel.transitions_button.click()
    assert panel.hint_label.text() == NO_CUT and editor.transition_samples.gallery is None
    view.set_playhead(20)
    view.split_at_playhead()
    view.select(None)
    panel.transitions_button.click()
    first = editor.workspace.document.project.timeline.tracks[0].clips[0]
    gallery = editor.transition_samples.gallery
    assert gallery is not None and view.selected_id == first.clip_id
    assert editor.editor_screen.inspector.transition.kind.isEnabled()
    kind = next(iter(gallery.buttons))
    gallery.buttons[kind].setChecked(True)
    gallery.use_button.click()
    first = editor.workspace.document.project.timeline.tracks[0].clips[0]
    assert first.transition_out.kind is kind


def test_the_lists_start_a_drag_through_the_model_like_qt_does(editor, library):
    """O Qt pede os dados ao modelo, em C++: a lista tem de responder por esse caminho."""
    media_list = editor.editor_screen.media_panel.media_list
    media_list.item(1).setSelected(True)
    library_list = editor.editor_screen.library_panel.list
    library_list.setCurrentRow(0)
    for lst, mime in ((media_list, MEDIA_MIME), (library_list, LIBRARY_MIME)):
        assert lst.dragEnabled()
        data = lst.model().mimeData(lst.selectedIndexes())
        gc.collect()
        ids = dragged_ids(data, mime)
        assert ids and ids[0] in [i.data(Qt.ItemDataRole.UserRole) for i in lst.selectedItems()]
