"""Liga os botões das automações da timeline (fora da janela principal, para ela não crescer)."""

from collections.abc import Callable

from PySide6.QtWidgets import QWidget

from app.application.ports import UserPrompts, WaveformProvider
from app.application.use_cases import LibraryUseCases, MediaImporter, Workspace
from app.ui.automation.motion_controller import MotionController
from app.ui.automation.silence_controller import SilenceController
from app.ui.automation.sound_controller import CutSoundsController
from app.ui.automation.voice_controller import VoiceMixController
from app.ui.tasks import TaskRunner
from app.ui.timeline.panel import TimelinePanel


def build_automations(
    waveforms: WaveformProvider | None,
    runner: TaskRunner,
    workspace: Workspace,
    panel: TimelinePanel,
    prompts: UserPrompts,
    window: QWidget,
    *,
    library: LibraryUseCases,
    importer: MediaImporter,
    pause: Callable[[], object],
    report: Callable[[str], object],
) -> tuple[SilenceController, VoiceMixController, MotionController, CutSoundsController]:
    shared = (waveforms, runner, workspace, panel.view, prompts, window)
    silences, voice = SilenceController(*shared), VoiceMixController(*shared)
    motion = MotionController(*shared)
    sounds = CutSoundsController(*shared, library=library, importer=importer)
    for requested, controller in (
        (panel.silence_requested, silences),
        (panel.voice_requested, voice),
        (panel.motion_requested, motion),
        (panel.sounds_requested, sounds),
    ):
        requested.connect(lambda c=controller: (pause(), c.open()))
        controller.applied.connect(report)
    return silences, voice, motion, sounds
