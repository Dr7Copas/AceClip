"""Janela de um vídeo por cima: quando aparece, de que ponto do arquivo, se repete, como se
mistura e onde fica. Só monta um ``Overlay``."""

from dataclasses import replace
from fractions import Fraction

from PySide6.QtWidgets import QCheckBox, QComboBox, QDialog, QFormLayout, QWidget

from app.domain.media import MediaSource
from app.domain.overlays import Overlay, OverlayBlend
from app.ui.overlays.dialog import OverlayDialog

BLENDS = (
    ("Normal (usa a transparência do arquivo)", OverlayBlend.NORMAL),
    ("Somar a luz (o fundo preto some)", OverlayBlend.SCREEN),
)


class VideoOverlayDialog(OverlayDialog):
    def __init__(
        self,
        overlay: Overlay,
        rate: Fraction,
        source: MediaSource,
        project_end: int,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(overlay, rate, [], parent)
        self._source = source
        self._project_end = project_end
        self._source_in = overlay.source_in
        self.name_label.setText(source.display_name)
        self.name_label.setToolTip(str(source.path))
        form = self.layout()
        assert isinstance(form, QFormLayout)
        self.blend_combo = QComboBox()
        for text, value in BLENDS:
            self.blend_combo.addItem(text, value)
        self.blend_combo.setCurrentIndex(self.blend_combo.findData(overlay.blend))
        self.source_spin = self._seconds(0)
        self.source_spin.setValue(float(overlay.source_in))
        self.source_spin.setToolTip("Ponto do arquivo em que ele começa a tocar")
        self.loop_check = QCheckBox("Repetir até o fim escolhido")
        self.loop_check.setToolTip("Quando o arquivo acaba, ele recomeça do zero")
        self.loop_check.setChecked(overlay.loop)
        self.fill_check = QCheckBox("Cobrir a tela toda")
        self.fill_check.setChecked(overlay.fill)
        row, _role = form.getWidgetPosition(self.start_spin)
        form.insertRow(row, "Fundo", self.blend_combo)
        row, _role = form.getWidgetPosition(self.end_spin)
        form.insertRow(row + 1, "Pular do arquivo (s)", self.source_spin)
        form.insertRow(row + 2, "", self.loop_check)
        form.insertRow(row + 3, "", self.fill_check)
        self.loop_check.toggled.connect(self._on_loop)
        self.fill_check.toggled.connect(lambda _on: self._show_fill())
        self._show_fill()

    def _show_fill(self) -> None:
        for widget in (self.position_combo, self.size_spin):
            widget.setEnabled(not self.fill_check.isChecked())

    def _on_loop(self, repeat: bool) -> None:
        """Repetir sem esticar o fim não mudaria nada: vai até o fim do vídeo."""
        end = self._project_end / self._rate
        if repeat and end > Fraction(self.end_spin.value()):
            self.end_spin.setValue(float(end))

    def overlay(self) -> Overlay:
        # o campo mostra 2 casas: sem mexer nele, o valor exato fica
        source_in = Fraction(str(round(self.source_spin.value(), 2)))
        if source_in == round(self._source_in, 2):
            source_in = self._source_in
        built = replace(
            super().overlay(),
            blend=OverlayBlend(self.blend_combo.currentData()),
            source_in=source_in,
            loop=self.loop_check.isChecked(),
            fill=self.fill_check.isChecked(),
        )
        built.require_inside(self._source)
        return built


def ask_video_with_dialog(
    overlay: Overlay, rate: Fraction, source: MediaSource, project_end: int, parent: QWidget
) -> Overlay | None:
    dialog = VideoOverlayDialog(overlay, rate, source, project_end, parent)
    if dialog.exec() != QDialog.DialogCode.Accepted:
        return None
    return dialog.overlay()
