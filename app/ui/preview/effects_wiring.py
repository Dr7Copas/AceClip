"""Liga os efeitos do preview tocando às peças da janela."""

from collections.abc import Callable
from pathlib import Path

from PySide6.QtCore import QObject

from app.application.use_cases import ExportService
from app.ui.preview.controller import PreviewController
from app.ui.preview.effect_preparer import EffectPreparer
from app.ui.preview.effects import EffectPlayback, PreviewStack
from app.ui.preview.panel import PreviewPanel
from app.ui.preview.player import PreviewPlayer
from app.ui.preview.video_lane import VideoLane
from app.ui.tasks import TaskRunner


def build_effect_preview(
    preview: PreviewController,
    original: PreviewPlayer,
    lane: VideoLane,
    panel: PreviewPanel,
    export: ExportService,
    runner: TaskRunner,
    folder: Path,
    *,
    suspended: Callable[[], bool],
    parent: QObject,
) -> EffectPlayback:
    preparer = EffectPreparer(export, runner, folder, suspended, parent)
    playback = EffectPlayback(lane, preparer, preview.picture_offset_ms, parent)
    stack = PreviewStack(original.video_widget(), lane.video_widget())
    panel.set_video_widget(stack)
    playback.showing_changed.connect(stack.show_effects)
    playback.showing_changed.connect(panel.set_effects_showing)
    preparer.status_changed.connect(panel.show_effects_status)
    panel.effects_toggled.connect(playback.set_enabled)
    panel.effects_box.show()
    preview.state_changed.connect(playback.update)
    return playback
