"""Atalhos de edição que valem no editor inteiro, não só com a timeline em foco: dividir
(S ou Ctrl+B) e Play/Pause (Espaço). Aparecem no menu Editar.

Campos de texto e de número continuam recebendo as letras e o espaço; um botão alcançado
pelo teclado (Tab) continua sendo acionado com Espaço. Depois de um clique do mouse num
botão, o foco vai para a timeline, para o Espaço tocar em vez de apertar o botão de novo.
"""

from collections.abc import Callable

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtGui import QAction, QKeySequence
from PySide6.QtWidgets import QAbstractButton

from app.ui.screens import EditorScreen

NOTHING_TO_SPLIT = "Ponha o cursor sobre um clipe para dividir."


class EditingActions(QObject):
    def __init__(self, editor: EditorScreen, toggle_play: Callable[[], object], parent) -> None:
        super().__init__(parent)
        self._editor = editor
        self._panel = editor.timeline_panel
        self.split = QAction("Di&vidir no cursor", self)
        self.split.setShortcuts([QKeySequence("S"), QKeySequence("Ctrl+B")])
        self.split.triggered.connect(lambda _checked=False: self._split())
        self.play = QAction("&Play/Pause", self)
        self.play.setShortcut(QKeySequence(Qt.Key.Key_Space))
        self.play.triggered.connect(lambda _checked=False: toggle_play())
        self.set_enabled(False)
        for button in editor.findChildren(QAbstractButton):
            button.installEventFilter(self)

    @property
    def all(self) -> list[QAction]:
        return [self.split, self.play]

    def set_enabled(self, enabled: bool) -> None:
        for action in self.all:
            action.setEnabled(enabled)

    def _split(self) -> None:
        if not self._panel.view.split_at_playhead():
            self._panel.show_message(NOTHING_TO_SPLIT)

    def eventFilter(self, button: QObject, event: QEvent) -> bool:
        if event.type() == QEvent.Type.ShortcutOverride and event.key() == Qt.Key.Key_Space:
            event.accept()  # a tecla vai para o botão, não para o Play
        elif event.type() == QEvent.Type.MouseButtonRelease:
            QTimer.singleShot(0, self, lambda: self._leave(button))
        return super().eventFilter(button, event)

    def _leave(self, button: QAbstractButton) -> None:
        if self._editor.window().focusWidget() is button:
            self._panel.view.setFocus()
