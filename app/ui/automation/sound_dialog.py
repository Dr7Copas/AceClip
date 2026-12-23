"""Janela "Sons nos cortes": só coleta as escolhas e mostra o resultado calculado."""

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.application.use_cases.cut_sounds import CutRule, SoundPlan
from app.domain.library import LibraryItem, filter_items
from app.ui.automation.silence_dialog import RECALCULATE_MS, muted_label, seconds_spin
from app.ui.automation.voice_dialog import beats_box, spin_box

HINT = (
    "Marque um som, ou vários para se alternarem. O preview toca no máximo dois sons: com jogo, "
    "voz ou música junto, estes podem só ser ouvidos na exportação. Corte os vídeos antes: um "
    "corte feito depois, perto de um som, pode tirá-lo do lugar; refaça com “Trocar” marcado."
)
RULES = (
    ("Todos os cortes", CutRule.ALL),
    ("Só cortes com transição", CutRule.TRANSITION),
    ("Só cortes sem transição", CutRule.PLAIN),
    ("Nenhum corte", CutRule.NONE),
)
_ID = Qt.ItemDataRole.UserRole


class SoundDialog(QDialog):
    changed = Signal()
    remove_requested = Signal()
    listen_requested = Signal(str)  # item_id; vazio = parar

    def __init__(
        self,
        videos: list[tuple[str, str]],
        items: list[LibraryItem],
        favorites: frozenset[str],
        in_use: set[str],
        parent: QWidget | None = None,
        *,
        has_beats: bool = False,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Sons nos cortes")
        self.setMinimumWidth(540)
        # os que já estão na timeline primeiro, para achar o que tirar ou trocar
        self._items = sorted(items, key=lambda item: item.item_id not in in_use)
        self._favorites = favorites
        self._in_use = in_use
        self._names = {item.item_id: item.name for item in items}
        self.chosen: list[str] = []  # na ordem em que foram marcados
        self._listening = False
        layout = QVBoxLayout(self)
        layout.addWidget(muted_label(HINT))

        row = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Buscar som")
        self.search.setClearButtonEnabled(True)
        row.addWidget(self.search, 1)
        self.category = QComboBox()
        self.category.addItem("Todas as categorias", None)
        for name in sorted({item.category for item in items if item.category}):
            self.category.addItem(name, name)
        row.addWidget(self.category)
        self.only_favorites = QCheckBox("Favoritos")
        row.addWidget(self.only_favorites)
        layout.addLayout(row)
        self.list = QListWidget()
        self.list.setMinimumHeight(170)
        layout.addWidget(self.list, 1)
        row = QHBoxLayout()
        self.listen_button = QPushButton("Ouvir")
        self.listen_button.setAutoDefault(False)
        row.addWidget(self.listen_button)
        self.chosen_label = muted_label("")
        row.addWidget(self.chosen_label, 1)
        self.clear_button = QPushButton("Desmarcar todos")
        self.clear_button.setAutoDefault(False)
        row.addWidget(self.clear_button)
        layout.addLayout(row)

        form = QFormLayout()
        self.rule = QComboBox()
        for text, rule in RULES:
            self.rule.addItem(text, rule)
        form.addRow("Onde", self.rule)
        self.video = QComboBox()
        for track_id, name in videos:
            self.video.addItem(name, track_id)
        form.addRow("Cortes da trilha", self.video)
        self.markers = QCheckBox("Também nos marcadores da timeline")
        form.addRow(self.markers)
        self.beats = beats_box(has_beats)
        form.addRow(self.beats)
        self.interval = seconds_spin(0, 60_000, 1000)
        form.addRow("Tempo mínimo entre sons", self.interval)
        self.volume = spin_box(1, 200, 60, "%")
        form.addRow("Volume", self.volume)
        self.earlier = seconds_spin(-3000, 3000, 0)
        self.earlier.setToolTip(
            "Zero põe o ponto forte do som em cima do corte (nos sons que têm esse ponto; os "
            "outros começam no corte). Positivo adianta, negativo atrasa"
        )
        form.addRow("Adiantar", self.earlier)
        layout.addLayout(form)
        self.replace_existing = QCheckBox("Trocar os que já estão na timeline")
        self.replace_existing.setToolTip(
            "Tira antes todos os clipes dos sons marcados, também os postos à mão"
        )
        layout.addWidget(self.replace_existing)
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setTextVisible(False)
        layout.addWidget(self.progress)
        self.result = QLabel()
        self.result.setWordWrap(True)
        layout.addWidget(self.result)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.apply_button = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.apply_button.setText("Aplicar")
        self.apply_button.setObjectName("primary")
        self.apply_button.setEnabled(False)
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        self.remove_button = QPushButton("Tirar os sons marcados")
        self.remove_button.setToolTip(
            "Tira da timeline todos os clipes dos sons marcados, também os postos à mão"
        )
        self.remove_button.setAutoDefault(False)
        self.remove_button.clicked.connect(self.remove_requested)
        buttons.addButton(self.remove_button, QDialogButtonBox.ButtonRole.ResetRole)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.setInterval(RECALCULATE_MS)
        self._timer.timeout.connect(self.changed)
        for spin in (self.interval, self.volume, self.earlier):
            spin.valueChanged.connect(self._schedule)
        for combo in (self.rule, self.video):
            combo.currentIndexChanged.connect(self._schedule)
        for box in (self.markers, self.beats, self.replace_existing):
            box.toggled.connect(self._schedule)
        self.search.textChanged.connect(self._fill)
        self.category.currentIndexChanged.connect(self._fill)
        self.only_favorites.toggled.connect(self._fill)
        self.list.itemChanged.connect(self._checked)
        self.list.currentItemChanged.connect(self._update_listen)
        self.listen_button.clicked.connect(self._listen)
        self.clear_button.clicked.connect(self._clear)
        self._fill()
        self._show_chosen()

    def settings(self) -> SoundPlan:
        return SoundPlan(
            self.video.currentData(),
            CutRule(self.rule.currentData()),
            self.markers.isChecked(),
            round(self.interval.value() * 1000),
            self.volume.value(),
            round(self.earlier.value() * 1000),
            self.replace_existing.isChecked(),
            self.beats.isChecked(),
        )

    def show_busy(self, text: str) -> None:
        self.progress.setVisible(True)
        self.result.setText(text)
        self.apply_button.setEnabled(False)

    def show_result(self, text: str, can_apply: bool) -> None:
        self.progress.setVisible(False)
        self.result.setText(text)
        self.apply_button.setEnabled(can_apply)

    def set_listening(self, listening: bool) -> None:
        self._listening = listening
        self.listen_button.setText("Parar" if listening else "Ouvir")

    def _fill(self, *_args) -> None:
        shown = filter_items(
            self._items,
            self.search.text(),
            self.category.currentData(),
            self._favorites if self.only_favorites.isChecked() else None,
        )
        self.list.blockSignals(True)
        self.list.clear()
        for item in shown:
            used = "  ·  na timeline" if item.item_id in self._in_use else ""
            row = QListWidgetItem(f"{item.name}  ·  {item.category}{used}")
            row.setData(_ID, item.item_id)
            row.setFlags(row.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            on = item.item_id in self.chosen
            row.setCheckState(Qt.CheckState.Checked if on else Qt.CheckState.Unchecked)
            self.list.addItem(row)
        self.list.blockSignals(False)
        self._update_listen()

    def _checked(self, row: QListWidgetItem) -> None:
        item_id = row.data(_ID)
        on = row.checkState() is Qt.CheckState.Checked
        if on == (item_id in self.chosen):
            return
        if on:
            self.chosen.append(item_id)
        else:
            self.chosen.remove(item_id)
        self._show_chosen()
        self._schedule()

    def _clear(self) -> None:
        self.chosen.clear()
        self._fill()
        self._show_chosen()
        self._schedule()

    def _show_chosen(self) -> None:
        names = [self._names[item_id] for item_id in self.chosen]
        text = ", ".join(names[:3]) + (f" e mais {len(names) - 3}" if len(names) > 3 else "")
        self.chosen_label.setText(f"Marcados: {text}" if names else "Nenhum som marcado")
        self.clear_button.setEnabled(bool(names))
        self.remove_button.setEnabled(bool(names))

    def _update_listen(self, *_args) -> None:
        self.listen_button.setEnabled(self._listening or self.list.currentItem() is not None)

    def _listen(self) -> None:
        row = self.list.currentItem()
        self.listen_requested.emit("" if self._listening or row is None else row.data(_ID))

    def _schedule(self, *_args) -> None:
        self.apply_button.setEnabled(False)  # o resultado na tela ficou velho
        self._timer.start()
