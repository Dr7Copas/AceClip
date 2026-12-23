"""Janela "Importar pasta": o que foi encontrado, por tipo, com caixas para escolher, amostra,
categoria, origem e licença. Só mostra; nada entra na Biblioteca sem o "Adicionar"."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QPixmap
from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QTreeWidget,
    QTreeWidgetItem,
    QVBoxLayout,
    QWidget,
)

from app.domain.library import AssetDetails, FolderContents, FoundAsset, LibraryKind
from app.ui.automation.silence_dialog import muted_label
from app.ui.library.describe import counted, facts_text, font_style
from app.ui.library.details_form import SourceFields, text_field

GROUPS = {
    LibraryKind.SOUND: "Sons",
    LibraryKind.IMAGE: "Imagens",
    LibraryKind.VIDEO: "Vídeos",
    LibraryKind.FONT: "Fontes",
}
HINT = (
    "Os arquivos ficam onde estão: a Biblioteca só guarda o caminho. Se a pasta mudar de lugar, "
    "eles aparecem como não encontrados."
)
ASSET = Qt.ItemDataRole.UserRole
SAMPLE_WIDTH, SAMPLE_HEIGHT = 250, 150
SHOWN_FAILURES = 4
SHOWN_LICENSES = 2


class FolderDialog(QDialog):
    sample_requested = Signal(object)  # FoundAsset | None
    listen_requested = Signal(object)  # FoundAsset
    stop_requested = Signal()

    def __init__(self, folder: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Importar pasta")
        self.resize(980, 640)
        layout = QVBoxLayout(self)
        self.title = _plain_label(folder)
        layout.addWidget(self.title)
        layout.addWidget(muted_label(HINT))
        self.progress = QProgressBar()
        self.progress.setRange(0, 0)
        self.progress.setTextVisible(False)
        layout.addWidget(self.progress)

        columns = QHBoxLayout()
        layout.addLayout(columns, 1)
        self.tree = QTreeWidget()
        self.tree.setHeaderLabels(["Arquivo", "Pasta", "Dados", "Observação"])
        for column, width in enumerate((200, 90, 170)):
            self.tree.setColumnWidth(column, width)
        columns.addWidget(self.tree, 1)
        side = QVBoxLayout()
        self.sample = _plain_label("")
        self.sample.setFixedSize(SAMPLE_WIDTH, SAMPLE_HEIGHT)
        self.sample.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.sample.setStyleSheet("background: #15181d;")
        side.addWidget(self.sample)
        self.listen_button = QPushButton("Ouvir")
        self.listen_button.setCheckable(True)
        self.listen_button.setAutoDefault(False)
        side.addWidget(self.listen_button)
        side.addStretch()
        columns.addLayout(side)

        form = QFormLayout()
        row = QHBoxLayout()
        self.category_mode = QComboBox()
        self.category_mode.addItem("Nome da subpasta de cada arquivo", False)
        self.category_mode.addItem("Uma só para todos:", True)
        self.category = text_field(hint="Ex.: Tiros")
        row.addWidget(self.category_mode)
        row.addWidget(self.category, 1)
        form.addRow("Categoria", row)
        self.source = SourceFields(form)
        layout.addLayout(form)
        self.notes = _plain_label("")
        layout.addWidget(self.notes)

        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        self.add_button = buttons.button(QDialogButtonBox.StandardButton.Ok)
        self.add_button.setObjectName("primary")
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText("Cancelar")
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.tree.itemChanged.connect(lambda *_: self._update())
        self.tree.currentItemChanged.connect(lambda *_: self._on_current())
        self.listen_button.toggled.connect(self._on_listen)
        self.category_mode.currentIndexChanged.connect(lambda _i: self._update())
        self._leaves: list[QTreeWidgetItem] = []
        self._on_current()
        self._update()

    # --- leitura ---
    def show_progress(self, fraction: float, message: str) -> None:
        self.progress.setRange(0, 1000)
        self.progress.setValue(round(fraction * 1000))
        self.notes.setText(message)

    def show_failure(self, message: str) -> None:
        self.progress.hide()
        self.notes.setText(message)

    def show_contents(self, contents: FolderContents) -> None:
        self.progress.hide()
        self.tree.blockSignals(True)  # cada caixa posta refaria a contagem
        for kind, title in GROUPS.items():
            assets = [a for a in contents.found if a.kind is kind]
            if not assets:
                continue
            group = QTreeWidgetItem([f"{title} ({len(assets)})"])
            group.setFlags(group.flags() | Qt.ItemFlag.ItemIsAutoTristate)
            leaves = []
            for asset in assets:
                font = kind is LibraryKind.FONT  # vários pesos têm o mesmo nome de família
                about = (
                    f"família {asset.name}" if font else facts_text(asset.facts, "transparência")
                )
                texts = [asset.path.name, asset.folder, about, asset.note]
                leaf = QTreeWidgetItem(texts)
                leaf.setData(0, ASSET, asset)
                leaf.setToolTip(3, asset.note.replace("<", "‹"))
                state = Qt.CheckState.Checked if asset.suggested else Qt.CheckState.Unchecked
                leaf.setCheckState(0, state)
                leaves.append(leaf)
            group.addChildren(leaves)
            self.tree.addTopLevelItem(group)
            group.setExpanded(True)
            group.setFirstColumnSpanned(True)
            self._leaves += leaves
        self.tree.blockSignals(False)
        self.notes.setText(notes_text(contents))
        self._update()

    # --- escolhas ---
    def chosen(self) -> list[FoundAsset]:
        checked = Qt.CheckState.Checked
        return [leaf.data(0, ASSET) for leaf in self._leaves if leaf.checkState(0) == checked]

    def details(self) -> AssetDetails:
        one = self.category_mode.currentData()
        category = self.category.text().strip() if one else ""
        return AssetDetails(category, **self.source.values())

    def current(self) -> FoundAsset | None:
        item = self.tree.currentItem()
        return None if item is None else item.data(0, ASSET)

    def show_sample(self, image: QPixmap | None, text: str = "") -> None:
        self.sample.setStyleSheet("background: #15181d;")
        if image is None:
            self.sample.setText(text)
        else:
            self.sample.setPixmap(image)

    def show_font_sample(self, family: str, text: str) -> None:
        self.sample.setText(text)
        self.sample.setStyleSheet(f"background: #15181d; {font_style(family, 24)}")

    def set_listening(self, listening: bool) -> None:
        self.listen_button.blockSignals(True)
        self.listen_button.setChecked(listening)
        self.listen_button.setText("Parar" if listening else "Ouvir")
        self.listen_button.blockSignals(False)

    def _on_current(self) -> None:
        asset = self.current()
        self.listen_button.setVisible(asset is not None and asset.kind is LibraryKind.SOUND)
        self.show_sample(None)
        self.sample_requested.emit(asset)

    def _on_listen(self, on: bool) -> None:
        asset = self.current()
        if on and asset is not None:
            self.listen_requested.emit(asset)
        else:
            self.stop_requested.emit()

    def _update(self) -> None:
        chosen = self.chosen()
        self.category.setEnabled(bool(self.category_mode.currentData()))
        self.add_button.setEnabled(bool(chosen))
        text = counted([asset.kind for asset in chosen])
        self.add_button.setText(f"Adicionar {text}" if text else "Adicionar")


def notes_text(contents: FolderContents) -> str:
    """O que ficou de fora e por quê."""
    parts = []
    if not contents.found:
        parts.append("Nenhum arquivo novo para a Biblioteca nesta pasta.")
    if contents.truncated:
        parts.append(
            "São arquivos demais para uma vez: estes são os primeiros 3.000 novos. "
            "Depois de adicionar, leia a pasta de novo para ver os seguintes."
        )
    copies = sum(1 for a in contents.found if a.note)
    if copies:
        parts.append(f"{copies} sem marca: repetidos ou da mesma família de fonte.")
    if contents.already:
        parts.append(f"{contents.already} já na Biblioteca.")
    if contents.unsupported:
        parts.append(f"{contents.unsupported} de tipos que a Biblioteca não usa.")
    if contents.unreadable:
        parts.append(f"{contents.unreadable} subpasta(s) sem permissão de leitura.")
    if contents.failures:
        shown = "; ".join(contents.failures[:SHOWN_FAILURES])
        more = len(contents.failures) - SHOWN_FAILURES
        tail = f"; e mais {more}" if more > 0 else ""
        parts.append(f"Não puderam ser lidos: {shown}{tail}.")
    if contents.license_files:
        names = ", ".join(contents.license_files[:SHOWN_LICENSES])
        if len(contents.license_files) > SHOWN_LICENSES:
            names += " e outros"
        parts.append(f"Há {names} na pasta: leia ali o que a licença permite.")
    return " ".join(parts)


def _plain_label(text: str) -> QLabel:
    label = QLabel(text)
    label.setTextFormat(Qt.TextFormat.PlainText)  # nomes vêm de fora
    label.setWordWrap(True)
    return label
