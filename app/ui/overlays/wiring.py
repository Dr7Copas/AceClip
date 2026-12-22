"""Monta a aba Sobreposições e liga as fontes e imagens da Biblioteca a ela e ao estilo
das legendas (fora da janela principal, para ela não crescer)."""

from PySide6.QtCore import QObject

from app.application.ports import UserPrompts
from app.application.use_cases import Workspace
from app.domain.captions import CAPTION_FONTS
from app.ui.captions.controller import CaptionsController
from app.ui.library.controller import LibraryController
from app.ui.overlays.controller import ImportPaths, OverlaysController
from app.ui.screens.editor_screen import EditorScreen


def build_overlays(
    editor_screen: EditorScreen,
    workspace: Workspace,
    prompts: UserPrompts,
    library: LibraryController,
    captions: CaptionsController,
    import_paths: ImportPaths,
    parent: QObject,
) -> OverlaysController:
    view = editor_screen.timeline_panel.view
    overlays = OverlaysController(
        editor_screen.overlays_panel, workspace, prompts,
        playhead=lambda: view.playhead,
        fonts=lambda: [(f, None) for f in CAPTION_FONTS] + library.fonts(),
        import_paths=import_paths,
        parent=parent,
    )  # fmt: skip
    library.set_place_over(overlays.add_image_path, overlays.add_video_path)
    captions.user_fonts = library.fonts
    return overlays
