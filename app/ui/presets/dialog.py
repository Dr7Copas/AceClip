"""Janela "Presets": a lista, o que o escolhido muda, onde aplicar e o que fazer com ele. Só
mostra e emite pedidos; quem calcula e grava é o ``PresetsController``."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QGridLayout,
    QGroupBox,
    QHBoxLayout,
    QLabel,
    QListWidget,
    QListWidgetItem,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.application.use_cases.presets import CLIP_PARTS, PresetTarget
from app.domain.presets import Preset, PresetPart
from app.ui.automation.silence_dialog import muted_label
from app.ui.presets.describe import TITLES, part_text
from app.ui.style import HEADING_STYLE

HINT = (
    "Nada muda até você clicar em Aplicar. Desmarque o que não quiser. O preset troca os ajustes "
    "marcados que o clipe já tiver, e um desfazer volta tudo."
)
MINE, OURS = "Meus presets", "Do AceClip"


class PresetsDialog(QDialog):
    changed = Signal()  # outra escolha: refazer a conta
    save_requested = Signal()  # um preset novo, com o que está na timeline
    edit_requested = Signal()
    duplicate_requested = Signal()
    delete_requested = Signal()
    import_requested = Signal()
    export_requested = Signal()
    locate_requested = Signal()

    def __init__(
        self, targets: list[tuple[str, PresetTarget]], can_save: bool, parent: QWidget | None = None
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle("Presets")
        self.setMinimumWidth(700)
        self._can_save = can_save
        self._presets: dict[str, Preset] = {}
        layout = QVBoxLayout(self)
        layout.addWidget(muted_label(HINT))
        columns = QHBoxLayout()
        columns.setSpacing(16)
        layout.addLayout(columns, 1)

        left = QVBoxLayout()
        self.list = QListWidget()
        self.list.setMinimumSize(230, 260)
        left.addWidget(self.list, 1)
        grid = QGridLayout()
        self.save_button = self._button(
            "Salvar novo…",
            "Cria um preset com os ajustes do clipe selecionado e, se quiser, as legendas",
            self.save_requested)  # fmt: skip
        self.import_button = self._button(
            "Importar…", "Abre um arquivo .acepreset", self.import_requested
        )
        self.edit_button = self._button(
            "Editar…", "Muda o nome e o que ele guarda. Um do AceClip vira uma cópia sua",
            self.edit_requested)  # fmt: skip
        self.export_button = self._button(
            "Exportar…", "Grava um arquivo .acepreset para guardar ou enviar", self.export_requested
        )
        self.duplicate_button = self._button(
            "Duplicar", "Cria uma cópia sua", self.duplicate_requested
        )
        self.delete_button = self._button(
            "Apagar", "Apaga o preset; os projetos em que ele foi usado não mudam",
            self.delete_requested)  # fmt: skip
        buttons = (self.save_button, self.import_button, self.edit_button, self.export_button,
                   self.duplicate_button, self.delete_button)  # fmt: skip
        for index, button in enumerate(buttons):
            grid.addWidget(button, index // 2, index % 2)
        left.addLayout(grid)
        columns.addLayout(left, 2)

        right = QVBoxLayout()
        self.title = QLabel()
        self.title.setStyleSheet(HEADING_STYLE)
        self.title.setTextFormat(Qt.TextFormat.PlainText)  # nome e descrição podem vir de fora
        self.title.setWordWrap(True)
        self.description = muted_label("")
        self.description.setTextFormat(Qt.TextFormat.PlainText)
        right.addWidget(self.title)
        right.addWidget(self.description)
        box = QGroupBox("O que aplicar")
        rows = QVBoxLayout(box)
        self.checks = {part: QCheckBox() for part in PresetPart}
        for check in self.checks.values():
            check.toggled.connect(self._on_choice)
            rows.addWidget(check)
        self.replace_motion = QCheckBox("Trocar o zoom animado que o clipe já tiver")
        self.replace_motion.setToolTip(
            "Desmarcado, clipes com zoom ou foco em keyframes ficam como estão"
        )
        self.replace_motion.toggled.connect(self._on_choice)
        rows.addWidget(self.replace_motion)
        right.addWidget(box)
        line = QHBoxLayout()
        self.target_label = QLabel("Onde")
        self.target = QComboBox()
        for text, value in targets:
            self.target.addItem(text, value)
        self.target.currentIndexChanged.connect(self._on_choice)
        line.addWidget(self.target_label)
        line.addWidget(self.target, 1)
        right.addLayout(line)
        self.locate_button = self._button(
            "Localizar a tabela de cores…", "Mostra onde está o arquivo .cube deste preset",
            self.locate_requested)  # fmt: skip
        right.addWidget(self.locate_button)
        right.addStretch()
        self.result = QLabel()
        self.result.setWordWrap(True)
        self.result.setTextFormat(Qt.TextFormat.PlainText)
        right.addWidget(self.result)
        columns.addLayout(right, 3)

        bottom = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.apply_button = bottom.button(QDialogButtonBox.StandardButton.Ok)
        self.apply_button.setText("Aplicar")
        self.apply_button.setObjectName("primary")
        bottom.button(QDialogButtonBox.StandardButton.Cancel).setText("Fechar")
        bottom.accepted.connect(self.accept)
        bottom.rejected.connect(self.reject)
        layout.addWidget(bottom)
        self._filling = False
        self.list.currentItemChanged.connect(lambda *_: self._show_current())

    def _button(self, text: str, tip: str, signal) -> QPushButton:
        button = QPushButton(text)
        button.setToolTip(tip)
        button.setAutoDefault(False)
        button.clicked.connect(lambda: signal.emit())
        return button

    # --- lista ---
    def show_presets(self, presets: list[Preset], selected: str | None = None) -> None:
        self._presets = {preset.preset_id: preset for preset in presets}
        self.list.blockSignals(True)
        self.list.clear()
        for title, group in (
            (MINE, [p for p in presets if not p.builtin]),
            (OURS, [p for p in presets if p.builtin]),
        ):
            if not group:
                continue
            header = QListWidgetItem(title)
            header.setFlags(Qt.ItemFlag.NoItemFlags)
            self.list.addItem(header)
            for preset in group:
                item = QListWidgetItem(preset.name)
                item.setData(Qt.ItemDataRole.UserRole, preset.preset_id)
                self.list.addItem(item)
        rows = [i for i in range(self.list.count()) if self._id_at(i) is not None]
        wanted = next((i for i in rows if self._id_at(i) == selected), rows[0] if rows else -1)
        self.list.setCurrentRow(wanted)
        self.list.blockSignals(False)
        self._show_current()

    def _id_at(self, row: int) -> str | None:
        return self.list.item(row).data(Qt.ItemDataRole.UserRole)

    def current(self) -> Preset | None:
        item = self.list.currentItem()
        return self._presets.get(item.data(Qt.ItemDataRole.UserRole)) if item else None

    def _show_current(self) -> None:
        preset = self.current()
        self._filling = True
        self.title.setText(preset.name if preset else "")
        self.description.setText(preset.description if preset else "")
        self.description.setVisible(bool(preset and preset.description))
        for part, check in self.checks.items():
            has = preset is not None and part in preset.parts
            check.setVisible(has)
            check.setChecked(has)
            if has:
                text = f"{TITLES[part]}: {part_text(preset, part)}"
                check.setText(text.replace("&", "&&"))
        self._filling = False
        self.save_button.setEnabled(self._can_save)
        self.import_button.setEnabled(self._can_save)
        for button in (self.edit_button, self.export_button, self.duplicate_button):
            button.setEnabled(preset is not None and self._can_save)
        self.delete_button.setEnabled(preset is not None and not preset.builtin and self._can_save)
        self._on_choice()

    # --- escolhas ---
    def parts(self) -> tuple[PresetPart, ...]:
        preset = self.current()
        available = preset.parts if preset else ()
        return tuple(part for part in available if self.checks[part].isChecked())

    def chosen_target(self) -> PresetTarget:
        return self.target.currentData() or PresetTarget()

    def _on_choice(self, *_args) -> None:
        if self._filling:
            return
        chosen = self.parts()
        on_clips = bool(CLIP_PARTS & set(chosen))
        self.target.setEnabled(on_clips and self.target.count() > 0)
        self.target_label.setEnabled(self.target.isEnabled())
        self.replace_motion.setVisible(self.checks[PresetPart.MOTION].isChecked())
        self.changed.emit()

    def show_result(self, text: str, can_apply: bool, lut_missing: bool = False) -> None:
        self.result.setText(text)
        self.apply_button.setEnabled(can_apply)
        self.locate_button.setVisible(lut_missing)
