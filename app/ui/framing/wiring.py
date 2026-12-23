"""Monta a tela de enquadramento da janela."""

from __future__ import annotations

from collections.abc import Callable

from PySide6.QtCore import QObject

from app.application.ports import ThumbnailProvider
from app.application.use_cases import Workspace
from app.ui.framing.controller import FramingController
from app.ui.highlights import HighlightsController
from app.ui.preview import PreviewController, PreviewPlayer
from app.ui.screens import EditorScreen
from app.ui.tasks import TaskRunner


def build_framing(
    editor: EditorScreen,
    preview: PreviewController,
    player: PreviewPlayer,
    workspace: Workspace,
    thumbnails: ThumbnailProvider | None,
    runner: TaskRunner,
    highlights: HighlightsController,
    report: Callable[[str], None],
    parent: QObject,
) -> FramingController:
    media = editor.media_panel
    controller = FramingController(
        editor.preview_panel, player, workspace, thumbnails, runner,
        selected_media=media.selected_media_id, report=report, parent=parent,
    )  # fmt: skip
    preview.state_changed.connect(controller.update)
    preview.message_changed.connect(controller.show_message)
    media.media_list.currentItemChanged.connect(lambda *_: controller.refresh())
    editor.highlights_panel.current_changed.connect(controller.show_highlight)
    editor.preview_panel.framing.wide_toggled.connect(editor.set_wide_preview)
    highlights.use_layouts(controller.layout_for)
    return controller


__all__ = ["build_framing"]
