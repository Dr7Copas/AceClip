"""Campos de origem e licença, usados ao importar uma pasta e ao corrigir itens seus."""

from collections.abc import Sequence

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QLineEdit,
    QVBoxLayout,
    QWidget,
)

from app.application.use_cases.library import USER_CATEGORY
from app.domain.library import LibraryItem
from app.ui.automation.silence_dialog import muted_label

LICENSES = (
    "", "CC0 1.0", "CC BY 4.0", "CC BY 3.0", "SIL OFL 1.1", "Criado por mim",
    "Comprado (licença do vendedor)",
)  # fmt: skip
MANY = "Vários valores: escreva para trocar todos"
TEXT_LIMIT = 300


def text_field(value: str = "", hint: str = "") -> QLineEdit:
    field = QLineEdit(value)
    field.setMaxLength(TEXT_LIMIT)
    field.setPlaceholderText(hint)
    field.setCursorPosition(0)
    return field


class SourceFields:
    """Autor, licença, link e crédito, postos no formulário de quem usa."""

    def __init__(self, form: QFormLayout) -> None:
        self.author = text_field(hint="Quem fez (opcional)")
        self.license = QComboBox()
        self.license.setEditable(True)
        self.license.addItems(LICENSES)
        self.license.lineEdit().setPlaceholderText("Não informada")
        self.license.lineEdit().setMaxLength(TEXT_LIMIT)
        self.link = text_field(hint="Página de onde veio (opcional)")
        self.attribution = QCheckBox("Preciso citar o autor no vídeo ou na descrição")
        form.addRow("Autor", self.author)
        form.addRow("Licença", self.license)
        form.addRow("Link", self.link)
        form.addRow(self.attribution)

    def values(self) -> dict[str, object]:
        return {
            "author": self.author.text().strip(),
            "license": self.license.currentText().strip(),
            "source_url": self.link.text().strip(),
            "attribution_required": self.attribution.isChecked(),
        }


class DetailsDialog(QDialog):
    """Corrige categoria, origem e licença de um ou mais itens. Só o que mudar é gravado."""

    def __init__(self, items: Sequence[LibraryItem], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Dados do item" if len(items) == 1 else f"Dados de {len(items)} itens")
        self.setMinimumWidth(460)
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.category = text_field(hint=USER_CATEGORY)
        form.addRow("Categoria", self.category)
        self.source = SourceFields(form)
        layout.addLayout(form)
        layout.addWidget(muted_label("O AceClip só guarda o que você informar; não confere."))
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel
        )
        self.save_button = buttons.button(QDialogButtonBox.StandardButton.Save)
        self.save_button.setText("Salvar")
        self.save_button.setObjectName("primary")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)

        categories = {"" if i.category == USER_CATEGORY else i.category for i in items}
        for field, values in (
            (self.category, categories),
            (self.source.author, {i.author for i in items}),
            (self.source.license.lineEdit(), {i.license for i in items}),
            (self.source.link, {i.source_url for i in items}),
        ):
            if len(values) == 1:
                field.setText(next(iter(values)))
                field.setCursorPosition(0)
            else:
                field.clear()
                field.setPlaceholderText(MANY)
        duties = {i.attribution_required for i in items}
        self.source.attribution.setTristate(len(duties) > 1)
        if len(duties) == 1:
            self.source.attribution.setChecked(duties.pop())
        else:
            self.source.attribution.setCheckState(Qt.CheckState.PartiallyChecked)
        self._mixed_duty = self.source.attribution.checkState()
        self._start = self._values()

    def _values(self) -> dict[str, object]:
        return {"category": self.category.text().strip(), **self.source.values()}

    def changes(self) -> dict[str, object]:
        found = {k: v for k, v in self._values().items() if v != self._start[k]}
        state = self.source.attribution.checkState()
        found.pop("attribution_required", None)
        if state != self._mixed_duty:
            found["attribution_required"] = self.source.attribution.isChecked()
        return found


def ask_details_with_dialog(
    items: Sequence[LibraryItem], parent: QWidget
) -> dict[str, object] | None:
    dialog = DetailsDialog(items, parent)
    try:
        return dialog.changes() if dialog.exec() == QDialog.DialogCode.Accepted else None
    finally:
        dialog.deleteLater()
