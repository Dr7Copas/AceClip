"""Monta as peças de gameplay da janela (destaques, legendas e o fluxo Gameplay Clips)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtWidgets import QWidget

from app.application.ports import UserPrompts
from app.application.use_cases import (
    CaptionGenerator,
    HighlightFinder,
    ImportBatch,
    Workspace,
    gameplay_clips,
)
from app.domain.project import FrameRate
from app.ui.captions import CaptionsController
from app.ui.gameplay.flow import GameplayFlow
from app.ui.highlights import HighlightsController
from app.ui.screens import EditorScreen, StartScreen
from app.ui.tasks import TaskRunner


@dataclass(frozen=True)
class GameplayTools:
    highlights: HighlightsController
    captions: CaptionsController
    flow: GameplayFlow


def build_gameplay_tools(
    *,
    finder: HighlightFinder,
    runner: TaskRunner,
    workspace: Workspace,
    start_screen: StartScreen,
    editor_screen: EditorScreen,
    prompts: UserPrompts,
    model_missing: Callable[[], bool],
    frame_rate: Callable[[], FrameRate],
    import_paths: Callable[[list[Path], Callable[[ImportBatch], None]], bool],
    open_highlights: Callable[[str], None],
    export: Callable[[Path], None],
    other_unavailable: Callable[[], tuple[str | None, str | None]],
    parent: QWidget,
) -> GameplayTools:
    """``runner``: uma fila só para destaques e legendas (nunca duas transcrições juntas).
    ``other_unavailable``: motivos de importação e exportação indisponíveis (ou None)."""
    view = editor_screen.timeline_panel.view
    highlights = HighlightsController(
        editor_screen.highlights_panel,
        finder,
        runner,
        workspace,
        view,
        parent,
        model_missing=model_missing,
    )
    captions = CaptionsController(
        editor_screen.captions_panel,
        CaptionGenerator(finder),
        runner,
        workspace,
        view,
        prompts,
        parent,
        model_missing=model_missing,
    )

    def unavailable() -> str | None:
        importing, exporting = other_unavailable()
        return gameplay_clips.unavailable_reason(importing, finder.unavailable_reason, exporting)

    flow = GameplayFlow(
        start_screen,
        prompts,
        workspace,
        highlights,
        captions,
        frame_rate=frame_rate,
        import_paths=import_paths,
        open_highlights=open_highlights,
        export=export,
        unavailable=unavailable,
        model_missing=model_missing,
        parent=parent,
    )
    return GameplayTools(highlights, captions, flow)


__all__ = ["GameplayTools", "build_gameplay_tools"]
