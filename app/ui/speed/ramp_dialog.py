"""Janela "Rampa de velocidade": modelos prontos, curva editável e o efeito na duração."""

from collections.abc import Callable
from fractions import Fraction

from PySide6.QtCore import Signal
from PySide6.QtWidgets import (
    QCheckBox,
    QDialog,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QSpinBox,
    QVBoxLayout,
    QWidget,
)

from app.application.use_cases.speed_ramp import (
    Curve,
    RampShape,
    percent_at,
    shape,
)
from app.domain.timeline.speed import PERCENT_RANGE
from app.ui.speed.curve_view import CurveView
from app.ui.style import MUTED_STYLE

HINT = (
    "Arraste os pontos. Clique duas vezes na curva para criar um ponto; Delete apaga o "
    "escolhido. O som mantém o tom. Num clipe longo, divida antes o trecho que quer mudar."
)
_SHAPES = (
    ("Acelerar", RampShape.SPEED_UP, "Começa lento e termina rápido"),
    ("Frear", RampShape.SLOW_DOWN, "Começa rápido e termina lento"),
    ("Lento no meio", RampShape.SLOW_MIDDLE, "Rápido, câmera lenta no meio e rápido de novo"),
    ("Rápido no meio", RampShape.FAST_MIDDLE, "Lento, rápido no meio e lento de novo"),
)


class RampDialog(QDialog):
    apply_requested = Signal()
    remove_requested = Signal()

    def __init__(
        self,
        curve: Curve,
        cursor: Fraction | None,
        describe: Callable[[Curve, bool], tuple[str, bool]],
        parent: QWidget | None = None,
    ) -> None:
        """``describe``: (texto sobre a duração, se dá para aplicar) para uma curva."""
        super().__init__(parent)
        self.setWindowTitle("Rampa de velocidade")
        self.setMinimumWidth(560)
        self._describe = describe
        self._cursor = cursor
        layout = QVBoxLayout(self)

        shapes = QHBoxLayout()
        self.shape_buttons: dict[RampShape, QPushButton] = {}
        for name, kind, tip in _SHAPES:
            button = _button(name, tip)
            button.clicked.connect(lambda _c=False, k=kind: self._use_shape(k))
            shapes.addWidget(button)
            self.shape_buttons[kind] = button
        self.cursor_button = _button(
            "Lento no cursor", "Câmera lenta bem onde está o cursor da timeline"
        )
        self.cursor_button.setEnabled(cursor is not None)
        self.cursor_button.clicked.connect(
            lambda: self._use_shape(RampShape.SLOW_MIDDLE, self._cursor)
        )
        shapes.addWidget(self.cursor_button)
        layout.addLayout(shapes)

        values = QHBoxLayout()
        self.slow = _percent(40)
        self.fast = _percent(200)
        self.slow.setRange(PERCENT_RANGE[0], 100)
        self.fast.setRange(100, PERCENT_RANGE[1])
        for title, spin in (
            ("Nos modelos, lento é", self.slow),
            ("e rápido é", self.fast),
        ):
            values.addWidget(QLabel(title))
            values.addWidget(spin)
        values.addStretch(1)
        layout.addLayout(values)

        self.view = CurveView()
        self.view.cursor_place = cursor
        layout.addWidget(self.view, 1)
        hint = QLabel(HINT)
        hint.setWordWrap(True)
        hint.setStyleSheet(MUTED_STYLE)
        layout.addWidget(hint)

        point = QHBoxLayout()
        self.place_spin = _percent(0)
        self.place_spin.setRange(0, 100)
        self.place_spin.setAccessibleName("Posição do ponto no clipe")
        self.speed_spin = _percent(100)
        self.speed_spin.setAccessibleName("Velocidade do ponto")
        self.remove_point_button = _button("Apagar ponto", "")
        self.remove_point_button.clicked.connect(self.view.remove_current)
        self.place_spin.valueChanged.connect(self._point_typed)
        self.speed_spin.valueChanged.connect(self._point_typed)
        for widget in (
            QLabel("Ponto em"), self.place_spin, QLabel("do clipe, a"), self.speed_spin,
            QLabel("da velocidade"),
        ):  # fmt: skip
            point.addWidget(widget)
        point.addStretch(1)
        point.addWidget(self.remove_point_button)
        layout.addLayout(point)

        self.push = QCheckBox("Mover o que vem depois para acompanhar a nova duração")
        self.push.setToolTip(
            "Clipes seguintes nas mesmas trilhas, sobreposições e marcadores depois do clipe. "
            "Clipes soltos em outras trilhas (música, sons nos cortes) ficam onde estão"
        )
        self.push.setChecked(True)
        self.push.toggled.connect(lambda _on: self._refresh())
        layout.addWidget(self.push)
        self.result = QLabel()
        self.result.setWordWrap(True)
        layout.addWidget(self.result)

        buttons = QHBoxLayout()
        self.remove_button = _button("Remover rampa", "Volta o clipe à velocidade normal")
        self.remove_button.setEnabled(bool(curve))
        self.remove_button.clicked.connect(self.remove_requested)
        self.cancel_button = _button("Cancelar", "")
        self.cancel_button.clicked.connect(self.reject)
        self.apply_button = _button("Aplicar", "")
        self.apply_button.setObjectName("primary")
        self.apply_button.clicked.connect(self.apply_requested)
        buttons.addWidget(self.remove_button)
        buttons.addStretch(1)
        buttons.addWidget(self.cancel_button)
        buttons.addWidget(self.apply_button)
        layout.addLayout(buttons)

        self.view.changed.connect(self._refresh)
        self.view.selected.connect(lambda _i: self._show_point())
        if len(curve) >= 2:
            self.view.set_curve(curve)
        else:
            self._use_shape(RampShape.SLOW_MIDDLE, cursor)

    @property
    def curve(self) -> Curve:
        return self.view.curve

    def show_error(self, text: str) -> None:
        self.result.setText(text)

    def _use_shape(self, kind: RampShape, middle: Fraction | None = None) -> None:
        places = {} if middle is None else {"middle": middle}
        self.view.set_curve(shape(kind, self.slow.value(), self.fast.value(), **places))

    def _point_typed(self, _value: int) -> None:
        index = self.view.current
        if index < 0:
            return
        point = self.view.curve[index]
        place = point.place
        if self.place_spin.value() != round(place * 100):  # só o campo mexido muda o ponto
            place = Fraction(self.place_spin.value(), 100)
        self.view.change_point(index, place, self.speed_spin.value())

    def _show_point(self) -> None:
        index = self.view.current
        chosen = 0 <= index < len(self.view.curve)
        for widget in (self.place_spin, self.speed_spin):
            widget.setEnabled(chosen)
        self.remove_point_button.setEnabled(chosen and len(self.view.curve) > 2)
        if not chosen:
            return
        point = self.view.curve[index]
        for spin, value in (
            (self.place_spin, round(point.place * 100)),
            (self.speed_spin, percent_at((point,), point.place)),
        ):
            spin.blockSignals(True)
            spin.setValue(value)
            spin.blockSignals(False)

    def _refresh(self) -> None:
        self._show_point()
        text, valid = self._describe(self.view.curve, self.push.isChecked())
        self.result.setText(text)
        self.apply_button.setEnabled(valid)


def _button(text: str, tip: str) -> QPushButton:
    button = QPushButton(text)
    button.setToolTip(tip)
    button.setAutoDefault(False)  # Enter num campo não pode disparar um botão
    return button


def _percent(value: int) -> QSpinBox:
    spin = QSpinBox()
    spin.setRange(*PERCENT_RANGE)
    spin.setSingleStep(5)
    spin.setSuffix("%")
    spin.setValue(value)
    spin.setKeyboardTracking(False)
    return spin
