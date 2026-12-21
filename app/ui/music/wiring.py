"""Monta as peças de música da janela (batidas, montagem e o fluxo Music Edits)."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from PySide6.QtWidgets import QWidget

from app.application.ports import UserPrompts
from app.application.use_cases import (
    FootageAnalysis,
    ImportBatch,
    MusicAnalysis,
    Workspace,
    music_edits,
)
from app.domain.project import FrameRate
from app.ui.music.beats import BeatsController
from app.ui.music.controller import MusicController
from app.ui.music.flow import MusicEditsFlow
from app.ui.music.montage import MontageController
from app.ui.screens import EditorScreen, StartScreen
from app.ui.tasks import TaskRunner


@dataclass(frozen=True)
class MusicTools:
    beats: BeatsController
    montage: MontageController
    flow: MusicEditsFlow


def build_music_tools(
    *,
    music: MusicController,
    analysis: MusicAnalysis,
    footage: FootageAnalysis,
    footage_runner: TaskRunner,
    workspace: Workspace,
    start_screen: StartScreen,
    editor_screen: EditorScreen,
    prompts: UserPrompts,
    frame_rate: Callable[[], FrameRate],
    import_paths: Callable[[list[Path], Callable[[ImportBatch], None]], bool],
    other_unavailable: Callable[[], tuple[str | None, str | None]],
    parent: QWidget,
) -> MusicTools:
    """``other_unavailable``: motivos de importação e exportação indisponíveis (ou None)."""
    panel = editor_screen.media_panel
    beats = BeatsController(
        music, analysis, workspace, panel, editor_screen.timeline_panel.view, parent=parent
    )
    montage = MontageController(
        music, workspace, panel, parent=parent, footage=footage, footage_runner=footage_runner
    )

    def unavailable() -> str | None:
        importing, exporting = other_unavailable()
        return music_edits.unavailable_reason(importing, music.unavailable_reason, exporting)

    flow = MusicEditsFlow(
        start_screen,
        prompts,
        workspace,
        music,
        montage,
        panel,
        frame_rate=frame_rate,
        import_paths=import_paths,
        unavailable=unavailable,
        parent=parent,
    )
    return MusicTools(beats, montage, flow)


__all__ = ["MusicTools", "build_music_tools"]
