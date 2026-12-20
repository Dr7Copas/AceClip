"""Diálogo e ação "Formato do projeto"."""

from tests.ui.test_main_window import (
    clip_on_timeline,
    new_requests,
    services,
    settings_choices,
    timeline_clips,
    window,
)

from app.domain.project import Resolution
from app.ui.dialogs.format_dialog import FormatChoice, FormatDialog
from app.ui.main_window import MainWindow

__all__ = ["new_requests", "services", "settings_choices", "window"]  # fixtures reaproveitadas


def choose(dialog, resolution):
    combo = dialog.resolution_combo
    combo.setCurrentIndex(next(i for i in range(combo.count()) if combo.itemData(i) == resolution))


def test_fill_is_checked_when_the_shape_changes_unless_the_user_chose(qtbot):
    dialog = FormatDialog(Resolution.FULL_HD)
    qtbot.addWidget(dialog)
    assert not dialog.apply_button.isEnabled()  # nada mudou
    assert "Shorts, TikTok, Reels" in dialog.resolution_combo.itemText(4)

    choose(dialog, Resolution.VERTICAL_FULL_HD)
    assert dialog.apply_button.isEnabled() and dialog.fill_check.isChecked()
    choose(dialog, Resolution.UHD_4K)  # mesma proporção
    assert not dialog.fill_check.isChecked()

    dialog.fill_check.click()  # escolha do usuário: não muda mais sozinha
    choose(dialog, Resolution.SQUARE_1080)
    assert dialog.fill_check.isChecked()
    assert dialog.choice() == FormatChoice(Resolution.SQUARE_1080, True)


def test_format_action_converts_the_open_project(
    qtbot, window, new_requests, prompts, tmp_path, monkeypatch
):
    inspector, _ = clip_on_timeline(qtbot, window, new_requests, prompts, tmp_path)  # HD 720p
    asked = []

    def ask(current, parent):
        asked.append(current)
        return FormatChoice(Resolution.VERTICAL_FULL_HD, True)

    monkeypatch.setattr(window, "_ask_format", ask)
    assert window.format_action.isEnabled()

    assert MainWindow.change_format(window)

    assert asked == [Resolution.HD_720]
    assert window.editor_screen.resolution_label.text() == "1080×1920"
    assert timeline_clips(window)[0].zoom.base == 317
    assert window.undo_action.text() == "&Desfazer: mudar formato"
    assert inspector.framing.sliders["zoom"].value() == 317  # o inspetor acompanha
