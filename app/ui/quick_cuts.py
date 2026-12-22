"""Liga os cortes rápidos à timeline: um clique ou tecla, um passo de desfazer."""

from app.application.use_cases import Workspace
from app.application.use_cases.quick_cut import (
    LABELS,
    QuickCut,
    QuickCutKind,
    plan_quick_cut,
    quick_cut_target,
)
from app.ui.automation.silence_controller import losses_text
from app.ui.timeline.panel import TimelinePanel

NO_CLIP = "Ponha o cursor sobre um clipe para apagar um lado dele."
NO_SELECTION = "Selecione um clipe para apagar e juntar."
ONLY_THE_CLIP = "Só este clipe mudou: o espaço fecha quando o corte é no vídeo principal."


class QuickCuts:
    def __init__(self, workspace: Workspace, panel: TimelinePanel) -> None:
        self._workspace = workspace
        self._panel = panel

    def run(self, kind: QuickCutKind) -> bool:
        document, view = self._workspace.document, self._panel.view
        if document is None:
            return False
        if kind is QuickCutKind.WHOLE:
            clip_id = view.selected_id
        else:
            target = quick_cut_target(document.project.timeline, view.playhead, view.selected_id)
            clip_id = target.clip_id if target else None
        if clip_id is None:
            self._panel.show_message(NO_SELECTION if kind is QuickCutKind.WHOLE else NO_CLIP)
            return False
        frame = view.playhead
        done: list[QuickCut] = []

        def change(state):
            done.append(plan_quick_cut(document.project, clip_id, kind, frame))
            return done[0].change(state)

        if not self._workspace.apply_edit(LABELS[kind], change):
            return False
        view.set_playhead(done[0].playhead)
        cut = done[0].closed
        self._panel.show_message(ONLY_THE_CLIP if cut is None else losses_text(cut).strip())
        return True
