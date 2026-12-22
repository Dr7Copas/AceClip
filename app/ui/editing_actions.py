"""Ações de edição do menu Editar, com as teclas que o usuário pode trocar.

Dividir, cortes rápidos e Play/Pause valem no editor inteiro; apagar e pôr marcador, só com a
timeline em foco (Del numa lista não pode apagar um clipe). Campos de texto e de número
continuam recebendo as letras e o espaço; um botão alcançado pelo teclado (Tab) continua sendo
acionado com Espaço. Depois de um clique do mouse num botão, o foco vai para a timeline, para o
Espaço tocar em vez de apertar o botão de novo.
"""

from collections.abc import Callable

from PySide6.QtCore import QEvent, QObject, Qt, QTimer
from PySide6.QtGui import QAction
from PySide6.QtWidgets import QAbstractButton

from app.application.use_cases.quick_cut import QuickCutKind
from app.ui.screens import EditorScreen

NOTHING_TO_SPLIT = "Ponha o cursor sobre um clipe para dividir."


class EditingActions(QObject):
    def __init__(
        self,
        editor: EditorScreen,
        toggle_play: Callable[[], object],
        quick_cut: Callable[[QuickCutKind], object],
        parent,
    ) -> None:
        super().__init__(parent)
        self._editor = editor
        self._panel = panel = editor.timeline_panel
        view = panel.view
        self.split = self._action("Di&vidir no cursor", self._split)
        self.cut_left = self._action(
            "Apagar à &esquerda do cursor", lambda: quick_cut(QuickCutKind.LEFT)
        )
        self.cut_right = self._action(
            "Apagar à di&reita do cursor", lambda: quick_cut(QuickCutKind.RIGHT)
        )
        self.play = self._action("&Play/Pause", toggle_play)
        self.delete = self._action("&Apagar clipe", view.delete_selected, on_timeline=True)
        self.delete_close = self._action(
            "Apagar clipe e &juntar", lambda: quick_cut(QuickCutKind.WHOLE), on_timeline=True
        )
        self.marker = self._action(
            "Pôr &marcador", lambda: view.marker_requested.emit(view.playhead), on_timeline=True
        )
        for button, action in (
            (panel.cut_left_button, self.cut_left),
            (panel.cut_right_button, self.cut_right),
            (panel.delete_close_button, self.delete_close),
        ):
            button.clicked.connect(action.trigger)
        self.set_enabled(False)
        for button in editor.findChildren(QAbstractButton):
            button.installEventFilter(self)

    def _action(self, text: str, slot: Callable[[], object], *, on_timeline=False) -> QAction:
        action = QAction(text, self)
        action.triggered.connect(lambda _checked=False: slot())
        if on_timeline:
            action.setShortcutContext(Qt.ShortcutContext.WidgetShortcut)
            self._panel.view.addAction(action)
        return action

    @property
    def by_id(self) -> dict[str, QAction]:
        return {
            "split": self.split, "cut_left": self.cut_left, "cut_right": self.cut_right,
            "delete": self.delete, "delete_close": self.delete_close, "marker": self.marker,
            "play": self.play,
        }  # fmt: skip

    @property
    def all(self) -> list[QAction]:
        return list(self.by_id.values())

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
