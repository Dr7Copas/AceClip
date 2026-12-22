"""Botão "Cortar silêncios": prévia, aplicar num passo de desfazer, erros e cancelamento."""

import threading

import pytest
from tests.ui.test_main_window import (
    clip_on_timeline,
    create_project,
    new_requests,
    services,
    settings_choices,
    timeline_clips,
    window,
)

from app.domain.media import ThumbnailError
from app.domain.timeline import TrackKind

__all__ = ["new_requests", "services", "settings_choices", "window"]  # fixtures reaproveitadas
pytestmark = pytest.mark.ui
WAIT_MS = 5000


class Waves:
    """2 s de som e 1 s de silêncio, repetidos até o fim da mídia."""

    def __init__(self):
        self.calls = []
        self.answer = "ok"
        self.gate = None

    def peaks(self, source, stream_index, check_cancelled=None):
        self.calls.append(stream_index)
        while self.gate is not None and not self.gate.wait(0.01):
            check_cancelled()
        if self.answer == "falha":
            raise ThumbnailError("áudio ilegível")
        if self.answer == "sumiu":
            return None
        seconds = int(source.info.duration) + 1
        return b"".join((b"\x05" if s % 3 == 2 else b"\xc8") * 100 for s in range(seconds))


@pytest.fixture
def waves(window):
    window.silences.loader.waveforms = Waves()
    return window.silences.loader.waveforms


def open_dialog(qtbot, window):
    window.editor_screen.timeline_panel.silence_button.click()
    dialog = window.silences.dialog
    qtbot.waitUntil(lambda: dialog.progress.isHidden(), timeout=WAIT_MS)
    return dialog


def test_preview_apply_and_undo(qtbot, window, waves, new_requests, prompts, tmp_path):
    _inspector, view = clip_on_timeline(qtbot, window, new_requests, prompts, tmp_path)  # 25 fps
    before = window.workspace.document.project.timeline
    dialog = open_dialog(qtbot, window)
    assert dialog.apply_button.isEnabled() and "pausas cortadas" in dialog.result.text()
    assert view.cut_preview[0] == (54, 71)  # silêncio 50–75 com folga de 0,15 s
    view.grab()  # desenha a prévia sem erro
    assert window.workspace.document.project.timeline is before  # ainda não mudou nada

    cuts = len(view.cut_preview)
    dialog.min_silence.setValue(1.5)  # nenhuma pausa é tão longa
    assert not dialog.apply_button.isEnabled()  # resultado velho não pode ser aplicado
    qtbot.waitUntil(lambda: "Nenhuma pausa" in dialog.result.text(), timeout=WAIT_MS)
    assert view.cut_preview == ()
    dialog.min_silence.setValue(0.6)
    qtbot.waitUntil(dialog.apply_button.isEnabled, timeout=WAIT_MS)
    assert len(waves.calls) == 1  # mexer nas escolhas não lê o áudio de novo

    dialog.apply_button.click()
    videos = [c for c in timeline_clips(window) if c.kind is TrackKind.VIDEO]
    assert len(videos) >= cuts and view.cut_preview == () and window.silences.dialog is None
    after = window.workspace.document.project.timeline
    assert after.duration < before.duration
    assert "pausas cortadas" in window.statusBar().currentMessage()
    assert window.undo_action.text() == "&Desfazer: cortar silêncios"
    window.undo_action.trigger()
    assert window.workspace.document.project.timeline == before
    window.redo_action.trigger()
    assert window.workspace.document.project.timeline == after


def test_cancel_changes_nothing(qtbot, window, waves, new_requests, prompts, tmp_path):
    _inspector, view = clip_on_timeline(qtbot, window, new_requests, prompts, tmp_path)
    before = window.workspace.document.project.state()
    open_dialog(qtbot, window).reject()
    assert window.workspace.document.project.state() == before
    assert view.cut_preview == () and window.silences.dialog is None


def test_no_track_checked_and_reading_errors(qtbot, window, waves, new_requests, prompts, tmp_path):
    clip_on_timeline(qtbot, window, new_requests, prompts, tmp_path)
    dialog = open_dialog(qtbot, window)
    for check in dialog.track_checks.values():
        check.setChecked(False)
    qtbot.waitUntil(lambda: "Marque pelo menos uma" in dialog.result.text(), timeout=WAIT_MS)
    assert not dialog.apply_button.isEnabled()
    dialog.reject()
    for answer, text in (("falha", "áudio ilegível"), ("sumiu", "Arquivo não encontrado")):
        waves.answer = answer
        dialog = open_dialog(qtbot, window)
        assert text in dialog.result.text() and not dialog.apply_button.isEnabled()
        dialog.reject()


def test_closing_while_reading_cancels_and_reopening_works(
    qtbot, window, waves, new_requests, prompts, tmp_path
):
    clip_on_timeline(qtbot, window, new_requests, prompts, tmp_path)
    waves.gate = threading.Event()
    window.editor_screen.timeline_panel.silence_button.click()
    qtbot.waitUntil(lambda: bool(waves.calls), timeout=WAIT_MS)
    window.silences.dialog.reject()
    window.editor_screen.timeline_panel.silence_button.click()  # antes de a leitura parar
    dialog = window.silences.dialog
    qtbot.waitUntil(lambda: len(waves.calls) == 2, timeout=WAIT_MS)
    waves.gate.set()
    qtbot.waitUntil(dialog.apply_button.isEnabled, timeout=WAIT_MS)
    dialog.reject()


def test_button_needs_clips_and_ffmpeg(qtbot, window, new_requests, prompts, tmp_path):
    create_project(window, new_requests)
    button = window.editor_screen.timeline_panel.silence_button
    assert not button.isEnabled()


def test_without_ffmpeg_explains(qtbot, window, new_requests, prompts, tmp_path):
    clip_on_timeline(qtbot, window, new_requests, prompts, tmp_path)
    window.editor_screen.timeline_panel.silence_button.click()
    assert window.silences.dialog is None
    assert "indisponível" in prompts.errors[-1][1]
