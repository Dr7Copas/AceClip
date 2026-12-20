"""Janela "Modelos de IA": só mostra o estado de cada modelo e emite pedidos.

Quem pede consentimento, baixa e confere é o ``ModelsController``.
"""

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QHBoxLayout,
    QLabel,
    QProgressBar,
    QPushButton,
    QVBoxLayout,
    QWidget,
)

from app.application.use_cases import ModelState
from app.domain.models import ModelSpec
from app.ui.style import HEADING_STYLE, MUTED_STYLE


def describe_size(size: int) -> str:
    return f"{size / 1_000_000:,.0f} MB".replace(",", ".")


class ModelCard(QFrame):
    download_requested = Signal(object)  # ModelSpec
    install_file_requested = Signal(object)
    remove_requested = Signal(object)
    cancel_requested = Signal(object)

    def __init__(self, spec: ModelSpec, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.spec = spec
        self.setObjectName("panel")
        layout = QVBoxLayout(self)
        title = QLabel(spec.name)
        title.setStyleSheet(HEADING_STYLE)
        purpose = QLabel(spec.purpose)
        purpose.setWordWrap(True)
        details = QLabel(
            f"{describe_size(spec.size)} · Licença "
            f'<a href="{spec.license_url}">{spec.license_name}</a> · Origem: {spec.host}'
        )
        details.setTextFormat(Qt.TextFormat.RichText)
        details.setOpenExternalLinks(True)  # abre no navegador; nada é baixado
        details.setStyleSheet(MUTED_STYLE)
        self.status_label = QLabel()
        self.status_label.setWordWrap(True)
        self.location_label = QLabel()
        self.location_label.setWordWrap(True)
        self.location_label.setStyleSheet(MUTED_STYLE)
        self.location_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.progress = QProgressBar()
        self.progress.setRange(0, 100)
        self.progress.hide()
        self.download_button = QPushButton("Baixar…")
        self.download_button.setObjectName("primary")
        self.install_button = QPushButton("Instalar de um arquivo…")
        self.install_button.setToolTip("Usar uma cópia que você já tem (é conferida antes)")
        self.remove_button = QPushButton("Remover")
        self.cancel_button = QPushButton("Cancelar")
        self.cancel_button.hide()
        buttons = QHBoxLayout()
        for button in (
            self.download_button,
            self.install_button,
            self.remove_button,
            self.cancel_button,
        ):
            buttons.addWidget(button)
        buttons.addStretch()
        for widget in (title, purpose, details, self.status_label, self.location_label):
            layout.addWidget(widget)
        layout.addWidget(self.progress)
        layout.addLayout(buttons)
        self.download_button.clicked.connect(lambda: self.download_requested.emit(spec))
        self.install_button.clicked.connect(lambda: self.install_file_requested.emit(spec))
        self.remove_button.clicked.connect(lambda: self.remove_requested.emit(spec))
        self.cancel_button.clicked.connect(lambda: self.cancel_requested.emit(spec))

    def show_state(
        self, state: ModelState, location: Path | None, can_install: bool, busy: bool
    ) -> None:
        if state.installed:
            self.status_label.setText(f"✔ Instalado — {state.origin}")
            self.location_label.setText(str(state.path))
        else:
            self.status_label.setText("Não instalado")
            self.location_label.setText(f"Será instalado em: {location}" if location else "")
        for button in (self.download_button, self.install_button):
            button.setVisible(not state.installed and not busy)
            button.setEnabled(can_install)
        self.remove_button.setVisible(state.managed and not busy)
        self.cancel_button.setVisible(busy)
        self.progress.setVisible(busy)
        if not busy:
            self.progress.setValue(0)

    def show_progress(self, fraction: float, message: str) -> None:
        self.progress.setValue(round(fraction * 100))
        self.status_label.setText(message)


class ModelsDialog(QDialog):
    def __init__(self, specs: tuple[ModelSpec, ...], parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Modelos de IA")
        self.setMinimumWidth(560)
        layout = QVBoxLayout(self)
        intro = QLabel(
            "Os modelos rodam neste computador; nenhuma mídia é enviada para fora. "
            "Nada é baixado sem a sua confirmação."
        )
        intro.setWordWrap(True)
        intro.setStyleSheet(MUTED_STYLE)
        layout.addWidget(intro)
        self.cards = {spec.model_id: ModelCard(spec) for spec in specs}
        for card in self.cards.values():
            layout.addWidget(card)
        close = QPushButton("Fechar")
        close.clicked.connect(self.close)
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(close)
        layout.addLayout(row)
