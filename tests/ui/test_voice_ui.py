"""Botão "Música e voz": escolhas, prévia, um passo de desfazer, voltar ao fixo e erros."""

import pytest
from tests.ui.test_main_window import (
    clip_on_timeline,
    create_project,
    new_requests,
    services,
    settings_choices,
    window,
)
from tests.ui.test_silence_ui import WAIT_MS, Waves
from tests.unit.domain.test_timeline import media

from app.application.commands.timeline import AddAudioAtCursor, SetTrackFlags
from app.application.use_cases.voice_mix import TrackRole

__all__ = ["new_requests", "services", "settings_choices", "window"]  # fixtures reaproveitadas
pytestmark = pytest.mark.ui


@pytest.fixture
def waves(window):
    window.voice_mix.loader.waveforms = Waves()
    return window.voice_mix.loader.waveforms


@pytest.fixture
def with_music(qtbot, window, waves, new_requests, prompts, tmp_path):
    """Gravação com fala (2 s sim, 1 s não) e uma música embaixo."""
    clip_on_timeline(qtbot, window, new_requests, prompts, tmp_path)
    song = media(60, video=False, name="musica.mp3")
    window.workspace.add_media(window.workspace.document, (song,))
    window.workspace.run_timeline(AddAudioAtCursor(song.media_id, 0))
    return window


def timeline(window):
    return window.workspace.document.project.timeline


def open_dialog(qtbot, window):
    window.editor_screen.timeline_panel.voice_button.click()
    dialog = window.voice_mix.dialog
    qtbot.waitUntil(lambda: dialog.progress.isHidden(), timeout=WAIT_MS)
    return dialog


def test_lower_the_music_undo_and_return_to_fixed(qtbot, with_music, waves):
    window, before = with_music, timeline(with_music)
    view = window.editor_screen.timeline_panel.view
    dialog = open_dialog(qtbot, window)
    dialog.pause.setValue(0.9)
    qtbot.waitUntil(dialog.apply_button.isEnabled, timeout=WAIT_MS)
    assert "A música abaixa" in dialog.result.text() and view.cut_preview
    view.grab()
    assert timeline(window) is before and len(waves.calls) == 1  # só a voz é lida

    dialog.apply_button.click()
    after = timeline(window)
    assert after.tracks[:-1] == before.tracks[:-1]
    assert len(after.tracks[-1].clips[0].volume.keyframes) >= 4
    assert view.cut_preview == () and window.voice_mix.dialog is None
    assert "Volume ajustado em 1 clipe" in window.statusBar().currentMessage()
    view.grab()  # losangos dos keyframes
    window.undo_action.trigger()
    assert timeline(window) == before
    window.redo_action.trigger()

    dialog = open_dialog(qtbot, window)  # já animado: não mexe sem o usuário pedir
    assert not dialog.apply_button.isEnabled() and "já animado" in dialog.result.text()
    dialog.remove_button.click()
    assert timeline(window) == before and window.voice_mix.dialog is None
    assert window.undo_action.text() == "&Desfazer: voltar ao volume fixo"
    window.undo_action.trigger()
    assert timeline(window) == after


def test_choices_that_do_nothing_say_why(qtbot, with_music):
    window, before = with_music, timeline(with_music)
    dialog = open_dialog(qtbot, window)
    combos = list(dialog.roles.values())
    for combo in combos:
        combo.setCurrentIndex(combo.findData(TrackRole.NONE))
    qtbot.waitUntil(lambda: "qual trilha é a voz" in dialog.result.text(), timeout=WAIT_MS)
    combos[0].setCurrentIndex(combos[0].findData(TrackRole.VOICE))
    qtbot.waitUntil(lambda: "qual trilha abaixar" in dialog.result.text(), timeout=WAIT_MS)
    dialog.duck.setChecked(False)
    qtbot.waitUntil(lambda: "Marque o que fazer" in dialog.result.text(), timeout=WAIT_MS)
    dialog.level.setChecked(True)
    qtbot.waitUntil(lambda: "frases, hoje de" in dialog.result.text(), timeout=WAIT_MS)
    assert not dialog.target.isEnabled()
    dialog.auto_target.setChecked(False)
    dialog.target.setValue(-20)
    qtbot.waitUntil(lambda: "vão para -20 dB" in dialog.result.text(), timeout=WAIT_MS)
    dialog.reject()
    assert timeline(window) is before


def test_unreadable_audio_is_reported(qtbot, with_music, waves):
    waves.answer = "falha"
    dialog = open_dialog(qtbot, with_music)
    assert "ilegível" in dialog.result.text() and not dialog.apply_button.isEnabled()
    dialog.reject()


def test_without_audio_the_window_does_not_open(qtbot, window, waves, new_requests, prompts,
                                                tmp_path):  # fmt: skip
    create_project(window, new_requests)
    assert not window.voice_mix.open() and window.voice_mix.dialog is None


def test_locked_music_is_explained_in_the_window(qtbot, with_music):
    track = timeline(with_music).tracks[-1]
    with_music.workspace.run_timeline(SetTrackFlags(track.track_id, locked=True))
    dialog = open_dialog(qtbot, with_music)
    assert "está travada" in dialog.result.text() and not dialog.apply_button.isEnabled()
    dialog.reject()
