"""Atalhos do teclado: uma tecla por ação. As regras (reservadas, já usadas) são do domínio."""

from PySide6.QtCore import QSignalBlocker, Qt
from PySide6.QtGui import QKeySequence
from PySide6.QtWidgets import (
    QDialog,
    QDialogButtonBox,
    QGridLayout,
    QHBoxLayout,
    QKeySequenceEdit,
    QLabel,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from app.domain.errors import DomainValidationError
from app.domain.preferences import (
    SHORTCUT_ACTIONS,
    CustomShortcuts,
    effective_shortcuts,
    with_shortcut,
)
from app.ui.style import MUTED_STYLE

NOTE = (
    "Clique no campo e aperte a tecla. Setas, Home, End, Esc, Enter e Tab não mudam. "
    "Apagar e marcador valem com a timeline em foco."
)


class ShortcutsDialog(QDialog):
    def __init__(self, current: CustomShortcuts, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Atalhos do teclado")
        self.resize(640, 640)
        self.custom = current
        self.edits: dict[str, QKeySequenceEdit] = {}
        self.also: dict[str, QLabel] = {}
        self.removes: dict[str, QPushButton] = {}
        self.resets: dict[str, QPushButton] = {}
        layout = QVBoxLayout(self)
        note = QLabel(NOTE)
        note.setStyleSheet(MUTED_STYLE)
        note.setWordWrap(True)
        layout.addWidget(note)
        rows = QWidget()
        grid = QGridLayout(rows)
        for row, action in enumerate(SHORTCUT_ACTIONS):
            edit = QKeySequenceEdit()
            edit.setMaximumSequenceLength(1)
            edit.setMinimumWidth(110)
            edit.setAccessibleName(action.label)
            also = QLabel()
            also.setStyleSheet(MUTED_STYLE)
            reset = QPushButton("Padrão")
            reset.setAutoDefault(False)
            edit.keySequenceChanged.connect(
                lambda sequence, name=action.action_id: self._typed(name, sequence)
            )
            edit.editingFinished.connect(self._show)  # só Ctrl, sem outra tecla: volta a de antes
            remove = QPushButton("Tirar")
            remove.setToolTip("Deixa a ação sem atalho")
            remove.setAutoDefault(False)
            remove.clicked.connect(
                lambda _checked=False, name=action.action_id: self._change(name, None)
            )
            reset.clicked.connect(
                lambda _checked=False, a=action: self._change(a.action_id, a.defaults[0])
            )
            for column, widget in enumerate((QLabel(action.label), edit, also, remove, reset)):
                grid.addWidget(widget, row, column)
            self.edits[action.action_id] = edit
            self.also[action.action_id] = also
            self.removes[action.action_id] = remove
            self.resets[action.action_id] = reset
        grid.setColumnStretch(1, 1)
        area = QScrollArea()
        area.setWidgetResizable(True)
        area.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        area.setWidget(rows)
        layout.addWidget(area, 1)
        self.error_label = QLabel()
        self.error_label.setStyleSheet("color: #ff8f80;")
        self.error_label.setWordWrap(True)
        self.error_label.setTextFormat(Qt.TextFormat.PlainText)
        layout.addWidget(self.error_label)
        self.reset_all_button = QPushButton("Restaurar todos")
        self.reset_all_button.setAutoDefault(False)
        self.reset_all_button.clicked.connect(self._reset_all)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        save = buttons.button(QDialogButtonBox.StandardButton.Ok)
        save.setText("Salvar")
        save.setObjectName("primary")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        bottom = QHBoxLayout()
        bottom.addWidget(self.reset_all_button)
        bottom.addStretch()
        bottom.addWidget(buttons)
        layout.addLayout(bottom)
        self._show()

    def _typed(self, action_id: str, sequence: QKeySequence) -> None:
        if not sequence.isEmpty():  # o campo se esvazia antes de receber cada tecla
            self._change(action_id, sequence.toString(QKeySequence.SequenceFormat.PortableText))

    def _change(self, action_id: str, key: str | None) -> None:
        self.error_label.clear()
        try:
            self.custom = with_shortcut(self.custom, action_id, key)
        except DomainValidationError as error:
            self.error_label.setText(str(error))
        self._show()  # recusada: volta a tecla de antes

    def _reset_all(self) -> None:
        self.error_label.clear()
        self.custom = ()
        self._show()

    def _show(self) -> None:
        changed = dict(self.custom)
        for action_id, keys in effective_shortcuts(self.custom).items():
            edit = self.edits[action_id]
            sequence = QKeySequence(keys[0]) if keys else QKeySequence()
            if edit.keySequence() != sequence:
                with QSignalBlocker(edit):
                    edit.setKeySequence(sequence)
            others = [_native(key) for key in keys[1:]]
            self.also[action_id].setText(f"também {', '.join(others)}" if others else "")
            self.removes[action_id].setEnabled(bool(keys))
            self.resets[action_id].setEnabled(action_id in changed)


def _native(key: str) -> str:
    return QKeySequence(key).toString(QKeySequence.SequenceFormat.NativeText)


def ask_shortcuts_with_dialog(current: CustomShortcuts, parent: QWidget) -> CustomShortcuts | None:
    dialog = ShortcutsDialog(current, parent)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return dialog.custom
