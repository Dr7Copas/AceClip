"""Botão "Sons nos cortes": escolher, ouvir, aplicar e desfazer num passo só, repetir e tirar."""

import pytest
from PySide6.QtCore import Qt
from tests.ui.test_beats_ui import Ears
from tests.ui.test_beats_ui import open_dialog as open_beats
from tests.ui.test_library_ui import FakeAudition, SoundProber
from tests.ui.test_main_window import (
    clip_on_timeline,
    create_project,
    new_requests,
    services,
    settings_choices,
    window,
)

from app.application.commands.timeline import SplitClip
from app.application.use_cases import LibraryUseCases
from app.application.use_cases.cut_sounds import CutRule
from app.core.bootstrap import library_folder
from app.domain.timeline import TrackKind
from app.infrastructure.library import JsonLibraryStore, ManifestPacks

__all__ = ["new_requests", "services", "settings_choices", "window"]  # fixtures reaproveitadas
pytestmark = pytest.mark.ui
WAIT_MS = 5000


@pytest.fixture
def prober():
    return SoundProber()


@pytest.fixture
def cut(qtbot, window, new_requests, prompts, tmp_path):
    controller = window.cut_sounds
    controller.library = LibraryUseCases(
        JsonLibraryStore(tmp_path / "biblioteca"), packs=ManifestPacks(library_folder())
    )
    controller.auditions = []

    def audition(on_stopped, parent):
        controller.auditions.append(FakeAudition(on_stopped, parent))
        return controller.auditions[-1]

    controller.make_audition = audition
    clip_on_timeline(qtbot, window, new_requests, prompts, tmp_path)
    video = next(t for t in timeline(window).tracks if t.kind is TrackKind.VIDEO).clips[0]
    window.workspace.run_timeline(SplitClip(video.clip_id, 100))
    return window


def state(window):
    return window.workspace.document.project.state()


def timeline(window):
    return state(window).timeline


def open_dialog(window):
    window.editor_screen.timeline_panel.sounds_button.click()
    return window.cut_sounds.dialog


def check(dialog, text):
    dialog.search.setText(text)
    row = dialog.list.item(0)
    dialog.list.setCurrentItem(row)
    row.setCheckState(Qt.CheckState.Checked)


def wait_text(qtbot, dialog, text):
    qtbot.waitUntil(lambda: text in dialog.result.text(), timeout=WAIT_MS)


def test_apply_is_one_undo_step_with_the_media_and_can_be_removed(qtbot, cut):
    before = state(cut)
    dialog = open_dialog(cut)
    assert "Marque pelo menos um som" in dialog.result.text()
    assert dialog.list.count() > 500
    check(dialog, "Whoosh curto")
    qtbot.waitUntil(dialog.apply_button.isEnabled, timeout=WAIT_MS)
    assert "1 som numa trilha nova" in dialog.result.text()
    view = cut.editor_screen.timeline_panel.view
    assert view.cut_preview == ((96, 121),)  # 0,16 s a 25 fps antes do corte; 1 s de som
    assert state(cut) == before
    dialog.apply_button.click()
    after = state(cut)
    assert len(after.media) == len(before.media) + 1
    assert after.timeline.tracks[-1].clips[0].start == 96
    assert "1 som posto" in cut.statusBar().currentMessage()
    cut.undo_action.trigger()
    assert state(cut) == before
    cut.redo_action.trigger()
    assert state(cut) == after

    dialog = open_dialog(cut)
    assert "na timeline" in dialog.list.item(0).text()
    check(dialog, "Whoosh curto")
    wait_text(qtbot, dialog, "já tem um destes sons")
    assert not dialog.apply_button.isEnabled()
    dialog.remove_button.click()
    assert timeline(cut) == before.timeline and cut.cut_sounds.dialog is None
    assert cut.undo_action.text() == "&Desfazer: tirar sons"


def test_several_sounds_from_a_pack_stay_marked_while_searching(qtbot, cut):
    before = state(cut)
    dialog = open_dialog(cut)
    check(dialog, "Impacto")
    check(dialog, "Estouro")
    dialog.search.setText("zzz")
    assert dialog.list.count() == 0 and len(dialog.chosen) == 2
    assert "Estouro" in dialog.chosen_label.text()
    dialog.rule.setCurrentIndex(dialog.rule.findData(CutRule.NONE))
    wait_text(qtbot, dialog, "Escolha onde")
    dialog.markers.setChecked(True)
    wait_text(qtbot, dialog, "Nenhum momento")
    dialog.clear_button.click()
    wait_text(qtbot, dialog, "Marque pelo menos")
    dialog.reject()
    assert state(cut) == before


def test_listening_stops_with_the_window(qtbot, cut):
    dialog = open_dialog(cut)
    assert not dialog.listen_button.isEnabled()
    dialog.list.setCurrentRow(1)
    dialog.listen_button.click()
    (audition,) = cut.cut_sounds.auditions
    assert len(audition.played) == 1 and dialog.listen_button.text() == "Parar"
    dialog.listen_button.click()
    assert dialog.listen_button.text() == "Ouvir"
    dialog.listen_button.click()
    stopped = []
    audition.stop = lambda: stopped.append(True)
    dialog.reject()
    assert stopped


def test_a_file_that_cannot_be_read_is_explained(qtbot, cut, monkeypatch):
    from app.domain.library import LibraryError

    def broken(_item):
        raise LibraryError("Não foi possível preparar o som.")

    monkeypatch.setattr(cut.cut_sounds.library, "file_for", broken)
    before = state(cut)
    dialog = open_dialog(cut)
    check(dialog, "Impacto")
    wait_text(qtbot, dialog, "Não foi possível preparar")
    assert not dialog.apply_button.isEnabled()
    dialog.reject()
    assert state(cut) == before


def test_without_video_the_window_does_not_open(window, new_requests):
    create_project(window, new_requests)
    assert not window.cut_sounds.open() and window.cut_sounds.dialog is None


def test_sounds_on_the_beats_shown(qtbot, cut):
    dialog = open_dialog(cut)
    assert not dialog.beats.isEnabled()  # sem batidas à mostra
    dialog.reject()
    cut.beats.analyzer = Ears()  # uma por segundo: 25 quadros
    open_beats(qtbot, cut).apply_button.click()
    before = state(cut)
    beats = cut.beats.session.frames()
    dialog = open_dialog(cut)
    check(dialog, "Whoosh curto")
    dialog.rule.setCurrentIndex(dialog.rule.findData(CutRule.NONE))
    dialog.beats.setChecked(True)
    wait_text(qtbot, dialog, "sons")
    qtbot.waitUntil(dialog.apply_button.isEnabled, timeout=WAIT_MS)
    dialog.apply_button.click()
    starts = [c.start for t in timeline(cut).tracks[len(before.timeline.tracks) :] for c in t.clips]
    assert {b - 4 for b in beats if b >= 4} <= set(starts)  # 0,16 s antes de cada batida
    cut.undo_action.trigger()
    assert state(cut) == before
