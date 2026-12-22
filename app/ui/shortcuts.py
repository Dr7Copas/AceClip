"""Põe nas ações as teclas em vigor e abre a janela para trocá-las."""

from collections.abc import Callable, Mapping

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import QWidget

from app.application.ports import UserPrompts
from app.application.use_cases import PreferencesOperationError, SettingsUseCases
from app.domain.preferences import CustomShortcuts, effective_shortcuts
from app.ui.dialogs.shortcuts_dialog import ask_shortcuts_with_dialog

AskShortcuts = Callable[[CustomShortcuts, QWidget], CustomShortcuts | None]


class ShortcutsController(QObject):
    changed = Signal()

    def __init__(
        self,
        settings: SettingsUseCases,
        prompts: UserPrompts,
        actions: Mapping[str, QAction],
        parent: QWidget,
        ask: AskShortcuts = ask_shortcuts_with_dialog,
    ) -> None:
        super().__init__(parent)
        self._settings = settings
        self._prompts = prompts
        self._actions = dict(actions)
        self._window = parent
        self.ask = ask
        self.apply()

    def apply(self) -> None:
        for action_id, keys in effective_shortcuts(self._settings.current.shortcuts).items():
            self._actions[action_id].setShortcuts([QKeySequence(key) for key in keys])
        self.changed.emit()

    def hint(self, text: str, action_id: str) -> str:
        """``Exportar vídeo (Ctrl+E)``; só o texto se a ação está sem tecla."""
        keys = " ou ".join(
            key.toString(QKeySequence.SequenceFormat.NativeText)
            for key in self._actions[action_id].shortcuts()
        )
        return f"{text} ({keys})" if keys else text

    def open(self) -> None:
        chosen = self.ask(self._settings.current.shortcuts, self._window)
        if chosen is None:
            return
        try:
            self._settings.update(shortcuts=chosen)
        except PreferencesOperationError as error:
            self._prompts.show_error("Atalhos do teclado", error.message)
            return
        self.apply()
