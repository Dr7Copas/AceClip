"""Diálogo "Montar nas batidas": que clipes entram, a cada quantas batidas cortar e o volume
do jogo. Só coleta; quem monta é a aplicação (``plan_montage``)."""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QSpinBox,
    QWidget,
)

from app.application.use_cases import MontageRequest
from app.domain.music import STYLE_NAMES, MontageStyle
from app.ui.style import MUTED_STYLE

BEATS_CHOICES = (1, 2, 4)
HINT = (
    "Os cortes cobrem a música inteira na timeline: para um Short, apare a música antes. "
    "Os trechos dos clipes se revezam e se espalham por cada clipe (o conteúdo não é "
    "analisado). Montar de novo troca a montagem anterior, se ela estiver inteira na "
    "timeline. Zoom e fades aparecem com o preview pausado e na exportação. Tudo fica "
    "editável e Desfazer volta num passo só."
)


class MontageDialog(QDialog):
    def __init__(
        self,
        song: str,
        clips: list[tuple[str, str]],  # (media_id, nome)
        fill: bool,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"Montar nas batidas — {song}")
        self.setMinimumWidth(480)
        self.clip_list = QListWidget()
        for media_id, name in clips:
            item = QListWidgetItem(name)
            item.setData(Qt.ItemDataRole.UserRole, media_id)
            item.setFlags(item.flags() | Qt.ItemFlag.ItemIsUserCheckable)
            item.setCheckState(Qt.CheckState.Checked)
            self.clip_list.addItem(item)
        self.beats_combo = QComboBox()
        for beats in BEATS_CHOICES:
            self.beats_combo.addItem("1 batida" if beats == 1 else f"{beats} batidas", beats)
        self.beats_combo.setCurrentIndex(BEATS_CHOICES.index(2))
        self.style_combo = QComboBox()
        for style in MontageStyle:
            self.style_combo.addItem(STYLE_NAMES[style], style)
        self.volume_spin = QSpinBox()
        self.volume_spin.setRange(0, 100)
        self.volume_spin.setValue(25)
        self.volume_spin.setSuffix(" %")
        self.fill_check = QCheckBox("Preencher a tela (sem bordas pretas)")
        self.fill_check.setChecked(fill)
        hint = QLabel(HINT)
        hint.setStyleSheet(MUTED_STYLE)
        hint.setWordWrap(True)
        form = QFormLayout(self)
        form.addRow("Clipes", self.clip_list)
        form.addRow("Cortar a cada", self.beats_combo)
        form.addRow("Estilo", self.style_combo)
        form.addRow("Som dos clipes", self.volume_spin)
        form.addRow(self.fill_check)
        form.addRow(hint)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.apply_button = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.apply_button.setText("Montar")
        self.apply_button.setObjectName("primary")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)
        self.clip_list.itemChanged.connect(lambda _item: self._update())
        self._update()

    def chosen(self) -> tuple[str, ...]:
        items = (self.clip_list.item(row) for row in range(self.clip_list.count()))
        return tuple(
            item.data(Qt.ItemDataRole.UserRole)
            for item in items
            if item.checkState() == Qt.CheckState.Checked
        )

    def request(self, music_id: str) -> MontageRequest:
        return MontageRequest(
            music_id,
            self.chosen(),
            beats_per_cut=self.beats_combo.currentData(),
            game_volume=self.volume_spin.value(),
            fill=self.fill_check.isChecked(),
            style=MontageStyle(self.style_combo.currentData()),
        )

    def _update(self) -> None:
        self.apply_button.setEnabled(bool(self.chosen()))
