"""Abre a janela da rampa para um clipe e aplica o resultado num único Desfazer."""

from collections.abc import Callable

from PySide6.QtWidgets import QWidget

from app.application.use_cases import Workspace
from app.application.use_cases.speed_ramp import (
    Curve,
    can_ramp,
    cursor_place,
    curve_of,
    plan_ramp,
)
from app.domain.errors import DomainValidationError
from app.domain.project import AceClipProject
from app.domain.timing import frames_to_seconds
from app.ui.speed.ramp_dialog import RampDialog

TITLE = "Rampa de velocidade"
TOO_SHORT = "O clipe é curto demais para uma rampa (ou é uma foto, que não tem velocidade)."


class SpeedRampController:
    def __init__(
        self,
        workspace: Workspace,
        parent: QWidget,
        playhead: Callable[[], int],
        show_error: Callable[[str, str], None],
        pause: Callable[[], None],
    ) -> None:
        self._workspace = workspace
        self._parent = parent
        self._playhead = playhead
        self._show_error = show_error
        self._pause = pause
        self.dialog: RampDialog | None = None

    def open(self, clip_id: str) -> None:
        document = self._workspace.document
        if document is None or self.dialog is not None:
            return
        project = document.project
        _, clip = project.timeline.find(clip_id)
        if not can_ramp(project, clip):
            self._show_error(TITLE, TOO_SHORT)
            return
        self._pause()
        dialog = RampDialog(
            curve_of(project, clip),
            cursor_place(project, clip, self._playhead()),
            lambda curve, push: _describe(project, clip_id, curve, push),
            self._parent,
        )
        dialog.apply_requested.connect(lambda: self._apply(clip_id, dialog.curve))
        dialog.remove_requested.connect(lambda: self._apply(clip_id, ()))
        dialog.finished.connect(self._closed)
        self.dialog = dialog
        dialog.open()  # sobre a janela principal: a timeline não muda enquanto isso

    def _apply(self, clip_id: str, curve: Curve) -> None:
        document, dialog = self._workspace.document, self.dialog
        if document is None or dialog is None:
            return
        project = document.project
        try:
            plan = plan_ramp(project, clip_id, curve, dialog.push.isChecked())
        except DomainValidationError as error:
            dialog.show_error(str(error))
            return
        label = "rampa de velocidade" if curve else "remover rampa de velocidade"
        self._workspace.apply_edit(label, plan.applied_to)
        dialog.accept()

    def _closed(self, _result: int) -> None:
        dialog, self.dialog = self.dialog, None
        if dialog is not None:
            dialog.deleteLater()


def _describe(project: AceClipProject, clip_id: str, curve: Curve, push: bool) -> tuple[str, bool]:
    try:
        plan = plan_ramp(project, clip_id, curve, push)
    except DomainValidationError as error:
        return str(error), False

    def seconds(frames: int) -> str:
        return f"{float(frames_to_seconds(frames, project.frame_rate)):.1f} s".replace(".", ",")

    text = f"Duração do clipe: {seconds(plan.before)} → {seconds(plan.after)}."
    if plan.missing > 1:
        text += f" O clipe seguinte não deixa espaço: {seconds(plan.missing)} do fim ficam de fora."
    return text, True
