"""Liga os botões das automações da timeline (fora da janela principal, para ela não crescer)."""

from collections.abc import Callable

from PySide6.QtWidgets import QWidget

from app.application.ports import FrameReader, MusicAnalyzer, UserPrompts, WaveformProvider
from app.application.use_cases import LibraryUseCases, MediaImporter, Workspace
from app.application.use_cases.presets import PresetUseCases
from app.ui.automation.beats_controller import BeatsController
from app.ui.automation.beats_session import BeatSession
from app.ui.automation.motion_controller import MotionController
from app.ui.automation.silence_controller import SilenceController
from app.ui.automation.sound_controller import CutSoundsController
from app.ui.automation.suggestions_controller import SuggestionsController
from app.ui.automation.voice_controller import VoiceMixController
from app.ui.presets import PresetsController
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
    presets: PresetUseCases,
    music: MusicAnalyzer | None,
    frames: FrameReader | None,
    pause: Callable[[], object],
    report: Callable[[str], object],
) -> tuple[
    SilenceController,
    VoiceMixController,
    MotionController,
    CutSoundsController,
    PresetsController,
    BeatsController,
    SuggestionsController,
]:
    shared = (waveforms, runner, workspace, panel.view, prompts, window)
    silences, voice = SilenceController(*shared), VoiceMixController(*shared)
    motion = MotionController(*shared)
    sounds = CutSoundsController(*shared, library=library, importer=importer)
    looks = PresetsController(presets, workspace, panel.view, prompts, window)
    session = BeatSession(workspace, panel.view, window)
    beats = BeatsController(*shared, analyzer=music, session=session)
    suggestions = SuggestionsController(*shared, frames=frames)
    motion.beat_frames = sounds.beat_frames = session.frames
    for requested, controller in (
        (panel.silence_requested, silences),
        (panel.voice_requested, voice),
        (panel.motion_requested, motion),
        (panel.sounds_requested, sounds),
        (panel.presets_requested, looks),
        (panel.beats_requested, beats),
        (panel.suggestions_requested, suggestions),
    ):
        requested.connect(lambda c=controller: (pause(), c.open()))
        controller.applied.connect(report)
    return silences, voice, motion, sounds, looks, beats, suggestions
