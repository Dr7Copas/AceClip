"""Botão "Sugestões…": lista com motivo, marcar e desmarcar, aplicar num passo e desfazer."""

import pytest
from tests.ui.test_main_window import (
    clip_on_timeline,
    new_requests,
    services,
    settings_choices,
    window,
)
from tests.ui.test_silence_ui import WAIT_MS
from tests.unit.domain.test_movement import pan

from app.application.commands.timeline import SplitClip
from app.domain.captions import Caption, CaptionWord, new_caption_id
from app.domain.media import ThumbnailError
from app.domain.timeline import TrackKind, TransitionKind
from app.ui.automation.suggestions_dialog import SuggestionKind

__all__ = ["new_requests", "services", "settings_choices", "window"]  # fixtures reaproveitadas
pytestmark = pytest.mark.ui


class Sound:
    def __init__(self, levels):
        self.levels = levels

    def peaks(self, source, stream_index, check_cancelled=None):
        return self.levels


class Eyes:
    """Toda a imagem corre para a esquerda."""

    def __init__(self):
        self.calls = 0
        self.answer = pan(-4, 0)

    def read(self, source, start, seconds, rate, check_cancelled=None):
        self.calls += 1
        if isinstance(self.answer, Exception):
            raise self.answer
        return self.answer


@pytest.fixture
def cut(qtbot, window, new_requests, prompts, tmp_path):
    window.suggestions.frames = Eyes()
    clip_on_timeline(qtbot, window, new_requests, prompts, tmp_path)  # 25 fps
    # tira um pedaço do meio: o corte passa a juntar partes diferentes da gravação
    window.workspace.run_timeline(SplitClip(videos(window)[0].clip_id, 60))
    window.workspace.run_timeline(SplitClip(videos(window)[1].clip_id, 90))
    window.editor_screen.timeline_panel.view.select(videos(window)[1].clip_id)
    window.editor_screen.timeline_panel.delete_close_button.click()
    assert [c.start for c in videos(window)] == [0, 60]
    return window


def videos(window):
    timeline = window.workspace.document.project.timeline
    return next(t for t in timeline.tracks if t.kind is TrackKind.VIDEO).clips


def open_dialog(qtbot, window):
    window.editor_screen.timeline_panel.suggestions_button.click()
    dialog = window.suggestions.dialog
    settle(qtbot, dialog)
    return dialog


def settle(qtbot, dialog):
    qtbot.waitUntil(
        lambda: dialog.progress.isHidden() and not dialog._timer.isActive(), timeout=WAIT_MS
    )


def test_transition_is_suggested_with_the_reason_and_applied_in_one_step(qtbot, cut):
    before = cut.workspace.document.project.state()
    dialog = open_dialog(qtbot, cut)
    assert dialog.list.count() == 1
    text = dialog.list.item(0).text()
    assert "Chicote para a esquerda" in text and "antes e depois do corte" in text
    assert "1 de 1 corte com sugestão" in dialog.result.text()
    view = cut.editor_screen.timeline_panel.view
    assert view.cut_preview and cut.workspace.document.project.state() == before
    dialog.list.setCurrentRow(0)
    dialog.go_button.click()
    assert view.playhead == 60
    dialog.apply_button.click()
    assert videos(cut)[0].transition_out.kind is TransitionKind.WHIP
    assert cut.undo_action.text() == "&Desfazer: sugestões"
    cut.undo_action.trigger()
    assert cut.workspace.document.project.state() == before


def test_unmarking_survives_and_does_not_read_again(qtbot, cut):
    dialog = open_dialog(qtbot, cut)
    calls = cut.suggestions.frames.calls
    dialog.none_button.click()
    settle(qtbot, dialog)
    assert not dialog.apply_button.isEnabled()
    cut.suggestions.refresh()
    assert dialog.list.item(0).checkState().value == 0
    assert cut.suggestions.frames.calls == calls
    dialog.all_button.click()
    settle(qtbot, dialog)
    assert dialog.apply_button.isEnabled()
    dialog.reject()
    assert videos(cut)[0].transition_out is None
    assert cut.editor_screen.timeline_panel.view.cut_preview == ()


def test_still_picture_keeps_the_plain_cut_and_errors_are_shown(qtbot, cut):
    cut.suggestions.frames.answer = pan(0, 0)
    dialog = open_dialog(qtbot, cut)
    assert dialog.list.count() == 0 and "melhor o corte seco" in dialog.result.text()
    assert not dialog.apply_button.isEnabled()
    dialog.reject()
    cut.suggestions.frames.answer = ThumbnailError("Arquivo não encontrado: a.mp4")
    dialog = open_dialog(qtbot, cut)
    assert "não encontrado" in dialog.result.text() and not dialog.apply_button.isEnabled()


def test_impacts_use_sound_and_picture(qtbot, cut):
    levels = bytearray([95] * 2000)
    levels[100:130] = bytes([240] * 30)  # 1 s da gravação
    cut.suggestions.loader.waveforms = Sound(bytes(levels))
    dialog = open_dialog(qtbot, cut)
    assert dialog.impact_box.isHidden()
    dialog.kind.setCurrentIndex(dialog.kind.findData(SuggestionKind.IMPACTS))
    settle(qtbot, dialog)
    assert not dialog.impact_box.isHidden()
    assert "Zoom com tremida" in dialog.list.item(0).text()
    dialog.apply_button.click()
    assert videos(cut)[0].zoom.animated and videos(cut)[0].transition_out is None
    cut.undo_action.trigger()
    assert not videos(cut)[0].zoom.animated


def with_captions(window, *lines):
    source = window.workspace.document.project.media[0].media_id
    captions = []
    for number, text in enumerate(lines):
        start = number * 1000
        words = tuple(
            CaptionWord(start + 200 * i, start + 200 * i + 200, word)
            for i, word in enumerate(text.split())
        )
        captions.append(Caption(new_caption_id(), source, start, start + 900, text, words))
    window.workspace.replace_captions({source}, tuple(captions))


def lines(window):
    return [(c.text, c.emphasis) for c in window.workspace.document.project.captions]


def test_words_are_suggested_marked_and_undone(qtbot, cut):
    dialog = open_dialog(qtbot, cut)
    assert dialog.kind.findData(SuggestionKind.WORDS) < 0  # sem legendas não há o que sugerir
    dialog.reject()
    with_captions(cut, "fiz 30 abates", "eu vou ali")
    cut.suggestions.loader.waveforms = Sound(bytes([200] * 2000))
    dialog = open_dialog(qtbot, cut)
    dialog.kind.setCurrentIndex(dialog.kind.findData(SuggestionKind.WORDS))
    settle(qtbot, dialog)
    assert dialog.video_box.isHidden() and dialog.list.count() == 1
    assert "“30” (número): fiz 30 abates" in dialog.list.item(0).text()
    dialog.apply_button.click()
    assert lines(cut) == [("fiz 30 abates", (1,)), ("eu vou ali", ())]
    dialog = open_dialog(qtbot, cut)
    dialog.kind.setCurrentIndex(dialog.kind.findData(SuggestionKind.WORDS))
    settle(qtbot, dialog)
    assert "já marcada" in dialog.result.text() and not dialog.apply_button.isEnabled()
    dialog.reject()
    cut.undo_action.trigger()
    assert lines(cut)[0] == ("fiz 30 abates", ())


def test_words_can_be_marked_by_hand_in_the_captions_tab(qtbot, cut):
    with_captions(cut, "que jogada linda")
    panel = cut.captions.panel
    assert not panel.words_button.isEnabled()
    panel.list.setCurrentRow(0)
    panel.words_menu.aboutToShow.emit()
    _first, second, _third = panel.words_menu.actions()
    assert second.text() == "jogada" and not second.isChecked()
    second.trigger()
    assert lines(cut) == [("que jogada linda", (1,))]
    panel.words_menu.aboutToShow.emit()
    assert [a.isChecked() for a in panel.words_menu.actions()] == [False, True, False]
    panel.words_menu.actions()[1].trigger()
    assert lines(cut) == [("que jogada linda", ())]
    assert cut.undo_action.text() == "&Desfazer: destacar palavras"


def test_reading_shows_how_far_it_is(qtbot, cut):
    dialog = open_dialog(qtbot, cut)
    dialog.show_busy("lendo")
    assert dialog.progress.maximum() == 0  # ainda sem saber quanto falta
    dialog.show_progress(0.4)
    assert (dialog.progress.value(), dialog.progress.maximum()) == (40, 100)
    dialog.reject()
