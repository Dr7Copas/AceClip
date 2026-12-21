"""Diálogo "Montar nas batidas": que clipes entram, a cada quantas batidas cortar e o volume
do jogo. Só coleta; quem monta é a aplicação (``plan_montage``)."""

from PySide6.QtCore import Qt, QTime
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QSpinBox,
    QTimeEdit,
    QWidget,
)

from app.application.use_cases import MontageRequest
from app.application.use_cases.music_edits import Excerpt
from app.domain.music import STYLE_NAMES, MontageStyle
from app.ui.style import MUTED_STYLE

BEATS_CHOICES = (1, 2, 4)
AVOID_NOTE = (
    "Lê a imagem de cada clipe escolhido uma vez (~2 a 4 min por hora de vídeo, em segundo "
    "plano) e guarda o resultado. Telas escuras ficam sempre de fora; menus, mapas e telas "
    "de carregamento só quando o clipe tem outros trechos bastantes (jogos de câmera fixa "
    "também parecem parados). Nenhuma detecção é perfeita."
)
FLOW_HINT = (
    "Os cortes cobrem o trecho escolhido da música. Os trechos dos clipes se revezam e se "
    "espalham por cada clipe (sem a opção acima, o conteúdo dos clipes não é analisado). "
    "Zoom e fades aparecem com o preview pausado e na exportação. Tudo fica editável depois."
)
HINT = (
    "Os cortes cobrem a música inteira na timeline: para um Short, apare a música antes. "
    "Os trechos dos clipes se revezam e se espalham por cada clipe (sem a opção acima, o "
    "conteúdo dos clipes não é analisado). Montar de novo troca a montagem anterior, se ela "
    "estiver inteira na timeline. Zoom e fades aparecem com o preview pausado e na "
    "exportação. Tudo fica editável e Desfazer volta num passo só."
)


class MontageDialog(QDialog):
    def __init__(
        self,
        song: str,
        clips: list[tuple[str, str]],  # (media_id, nome)
        fill: bool,
        parent: QWidget | None = None,
        song_ms: int | None = None,  # com a duração: campo "Trecho da música" (fluxo)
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
        self.avoid_check = QCheckBox("Evitar telas escuras (e, quando der, menus e telas paradas)")
        self.avoid_check.setToolTip(AVOID_NOTE)
        hint = QLabel(HINT if song_ms is None else FLOW_HINT)
        hint.setStyleSheet(MUTED_STYLE)
        hint.setWordWrap(True)
        form = QFormLayout(self)
        self.excerpt_start = self.excerpt_end = None
        if song_ms is not None:
            self.excerpt_start, self.excerpt_end = (
                _time_edit(0, song_ms),
                _time_edit(song_ms, song_ms),
            )
            span = QWidget()
            row = QHBoxLayout(span)
            row.setContentsMargins(0, 0, 0, 0)
            row.addWidget(self.excerpt_start)
            row.addWidget(QLabel("até"))
            row.addWidget(self.excerpt_end)
            row.addStretch()
            form.addRow("Trecho da música", span)
            for edit in (self.excerpt_start, self.excerpt_end):
                edit.timeChanged.connect(lambda _time: self._update())
            note = QLabel(
                "Para um Short, escolha uns 30 a 60 s; o começo e o fim caem nas batidas."
            )
            note.setStyleSheet(MUTED_STYLE)
            note.setWordWrap(True)
            form.addRow(note)
        form.addRow("Clipes", self.clip_list)
        form.addRow("Cortar a cada", self.beats_combo)
        form.addRow("Estilo", self.style_combo)
        form.addRow("Som dos clipes", self.volume_spin)
        form.addRow(self.fill_check)
        form.addRow(self.avoid_check)
        avoid_note = QLabel(AVOID_NOTE)
        avoid_note.setStyleSheet(MUTED_STYLE)
        avoid_note.setWordWrap(True)
        form.addRow(avoid_note)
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
            avoid_bad=self.avoid_check.isChecked(),
        )

    def excerpt(self) -> Excerpt | None:
        if self.excerpt_start is None:
            return None
        return Excerpt(_ms(self.excerpt_start.time()), _ms(self.excerpt_end.time()))

    def _update(self) -> None:
        excerpt = self.excerpt()
        valid = excerpt is None or excerpt.end_ms > excerpt.start_ms
        self.apply_button.setEnabled(bool(self.chosen()) and valid)


def _time_edit(value_ms: int, maximum_ms: int) -> QTimeEdit:
    edit = QTimeEdit()
    edit.setDisplayFormat("mm:ss" if maximum_ms < 3_600_000 else "H:mm:ss")
    edit.setMaximumTime(QTime(0, 0).addMSecs(maximum_ms))
    edit.setTime(QTime(0, 0).addMSecs(value_ms))
    return edit


def _ms(value: QTime) -> int:
    return QTime(0, 0).msecsTo(value)
