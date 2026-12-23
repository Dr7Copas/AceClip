"""Botão "Transições…" da timeline: acha o corte, seleciona o clipe e abre as amostras."""

from collections.abc import Callable

from app.application.use_cases import Workspace
from app.application.use_cases.nearest_cut import nearest_cut
from app.ui.timeline.panel import TimelinePanel

NO_CUT = "Transições ficam entre dois clipes encostados: divida um clipe (Q) ou encoste outro."


def connect_transitions_button(
    panel: TimelinePanel, workspace: Workspace, open_samples: Callable[[str], None]
) -> None:
    def run() -> None:
        document = workspace.document
        if document is None:
            return
        view = panel.view
        clip_id = nearest_cut(document.project.timeline, view.playhead, view.selected_id)
        if clip_id is None:
            panel.show_message(NO_CUT)
            return
        view.select(clip_id)  # o painel de propriedades mostra a transição desse corte
        open_samples(clip_id)

    panel.transitions_requested.connect(run)
