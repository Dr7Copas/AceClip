"""Janela "Salvar preset" / "Editar preset": o nome e, em cada parte, de onde vem o ajuste (não
incluir, como está no preset, ou da timeline). Só monta um ``Preset``."""

from dataclasses import dataclass

from PySide6.QtWidgets import (
    QComboBox,
    QDialog,
    QDialogButtonBox,
    QFormLayout,
    QGroupBox,
    QLabel,
    QLineEdit,
    QVBoxLayout,
    QWidget,
)

from app.application.use_cases.presets import ClipLook
from app.domain.captions import CaptionStyle
from app.domain.errors import DomainValidationError
from app.domain.motion import MotionSettings
from app.domain.presets import NAME_LIMIT, ColorLook, Preset, PresetPart, new_preset_id
from app.domain.presets.model import DESCRIPTION_LIMIT
from app.ui.automation.silence_dialog import muted_label, seconds_spin
from app.ui.automation.voice_dialog import spin_box
from app.ui.presets.describe import (
    TITLES,
    captions_text,
    color_text,
    effects_text,
    transition_text,
)

KEYFRAMES_NOTE = (
    "Este clipe tem ajustes com keyframes. O preset guarda o valor no cursor, sem a animação."
)
NOT_KEPT = "Um preset não guarda enquadramento, velocidade, volume, sons nem sobreposições."
_TEXTS = {
    PresetPart.EFFECTS: effects_text,
    PresetPart.COLOR: color_text,
    PresetPart.TRANSITION: transition_text,
    PresetPart.CAPTIONS: captions_text,
}


@dataclass(frozen=True)
class TimelineLook:
    """O que há na timeline para guardar."""

    clip: ClipLook | None  # sem clipe de vídeo selecionado, só as legendas
    caption_style: CaptionStyle


class PresetEditDialog(QDialog):
    def __init__(self, preset: Preset | None, look: TimelineLook, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Editar preset" if preset else "Salvar preset")
        self.setMinimumWidth(520)
        self._base = preset
        layout = QVBoxLayout(self)
        form = QFormLayout()
        self.name = QLineEdit(preset.name if preset else "")
        self.name.setMaxLength(NAME_LIMIT)
        self.name.setPlaceholderText("Ex.: Abertura dos vídeos")
        self.description = QLineEdit(preset.description if preset else "")
        self.description.setMaxLength(DESCRIPTION_LIMIT)
        self.description.setCursorPosition(0)  # um texto longo aparece do começo
        self.description.setPlaceholderText("Opcional")
        form.addRow("Nome", self.name)
        form.addRow("Descrição", self.description)
        self._values: dict[PresetPart, list[object]] = {}
        self.combos: dict[PresetPart, QComboBox] = {}
        for part, now in _available(look).items():
            form.addRow(TITLES[part], self._part_combo(part, now, preset is None))
        layout.addLayout(form)

        motion = preset.motion if preset else None
        shown = motion or MotionSettings()
        self.motion = QGroupBox(TITLES[PresetPart.MOTION] + ", nos cortes")
        self.motion.setCheckable(True)
        self.motion.setChecked(motion is not None)
        fields = QFormLayout(self.motion)
        self.zoom = spin_box(0, 100, shown.zoom_percent, "%")
        self.shake = spin_box(0, 10, shown.shake, "")
        self.duration = seconds_spin(200, 3000, shown.duration_ms)
        fields.addRow("Zoom", self.zoom)
        fields.addRow("Tremida (0 a 10)", self.shake)
        fields.addRow("Duração", self.duration)
        layout.addWidget(self.motion)
        if look.clip is None:
            layout.addWidget(
                muted_label("Para guardar cor e efeitos, selecione antes um clipe de vídeo.")
            )
        elif look.clip.had_keyframes:
            layout.addWidget(muted_label(KEYFRAMES_NOTE))
        layout.addWidget(muted_label(NOT_KEPT))
        self.problem = QLabel()
        self.problem.setWordWrap(True)
        layout.addWidget(self.problem)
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
        self.name.textChanged.connect(self._check)
        for combo in self.combos.values():
            combo.currentIndexChanged.connect(self._check)
        self.motion.toggled.connect(self._check)
        for spin in (self.zoom, self.shake):
            spin.valueChanged.connect(self._check)
        self._check()

    def _part_combo(self, part: PresetPart, now: object, new: bool) -> QWidget:
        kept = getattr(self._base, part.value) if self._base else None
        combo = QComboBox()
        combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        values: list[object] = [None]
        combo.addItem("Não incluir")
        write = _TEXTS[part]
        if kept is not None:
            values.append(kept)
            combo.addItem(f"Como está: {write(kept)}")
        if now is not None and now != kept:
            values.append(now)
            source = "Do projeto" if part is PresetPart.CAPTIONS else "Do clipe"
            combo.addItem(f"{source}: {write(now)}")
        # novo: entra o que o clipe realmente tem de diferente
        used = kept is not None or (new and _worth_keeping(part, now))
        combo.setCurrentIndex(1 if used else 0)
        combo.setEnabled(len(values) > 1)
        self._values[part], self.combos[part] = values, combo
        return combo

    def preset(self) -> Preset:
        """Levanta ``DomainValidationError`` se ainda falta algo."""
        parts = {
            part.value: self._values[part][combo.currentIndex()]
            for part, combo in self.combos.items()
        }
        if self.motion.isChecked():
            parts["motion"] = MotionSettings(
                self.zoom.value(), self.shake.value(), round(self.duration.value() * 1000)
            )
        base = self._base
        return Preset(
            base.preset_id if base else new_preset_id(),
            self.name.text(),
            self.description.text().strip(),
            builtin=base.builtin if base else False,
            **parts,
        )

    def _check(self, *_args) -> None:
        try:
            self.preset()
            problem = ""
        except DomainValidationError as error:
            problem = str(error)
        self.problem.setText(problem)
        self.save_button.setEnabled(not problem)


def _available(look: TimelineLook) -> dict[PresetPart, object]:
    clip = look.clip
    return {
        PresetPart.EFFECTS: clip and clip.effects,
        PresetPart.COLOR: clip and clip.color,
        PresetPart.TRANSITION: clip and clip.transition,
        PresetPart.CAPTIONS: look.caption_style,
    }


def _worth_keeping(part: PresetPart, now: object) -> bool:
    if part is PresetPart.CAPTIONS:
        return False  # vale para o projeto inteiro: só entra se o usuário escolher
    return bool(now) and now != ColorLook()


def ask_preset_with_dialog(
    preset: Preset | None, look: TimelineLook, parent: QWidget
) -> Preset | None:
    dialog = PresetEditDialog(preset, look, parent)
    try:
        accepted = dialog.exec() == QDialog.DialogCode.Accepted
        return dialog.preset() if accepted else None
    finally:
        dialog.deleteLater()
