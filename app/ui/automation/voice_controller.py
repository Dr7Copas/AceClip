"""Liga a janela "Música e voz" à leitura do áudio (em background) e ao projeto."""

from dataclasses import replace

from PySide6.QtCore import QObject, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QWidget

from app.application.ports import UserPrompts, WaveformProvider
from app.application.use_cases import Workspace
from app.application.use_cases.silence_cut import level_keys
from app.application.use_cases.voice_mix import (
    MixSettings,
    TrackRole,
    VoiceMix,
    mix_tracks,
    plan_voice_mix,
    without_animation,
)
from app.domain.errors import DomainValidationError
from app.ui.automation.levels import READING, LevelLoader
from app.ui.automation.voice_dialog import VoiceDialog
from app.ui.tasks import TaskRunner
from app.ui.timeline.widget import TimelineWidget

TITLE = "Música e voz"
UNAVAILABLE = "Leitura de áudio indisponível (o FFmpeg não foi encontrado)."
NO_AUDIO = "Coloque na timeline um clipe com som antes."
LOWERED = QColor(240, 170, 40, 70)


class VoiceMixController(QObject):
    applied = Signal(str)  # mensagem do que foi feito

    def __init__(
        self,
        waveforms: WaveformProvider | None,
        runner: TaskRunner,
        workspace: Workspace,
        view: TimelineWidget,
        prompts: UserPrompts,
        window: QWidget,
    ) -> None:
        super().__init__(window)
        self.loader = LevelLoader(waveforms, runner, "Ler áudio para música e voz")
        self._workspace = workspace
        self._view = view
        self._prompts = prompts
        self._window = window
        self._mix: VoiceMix | None = None
        self.dialog: VoiceDialog | None = None

    def open(self) -> bool:
        document = self._workspace.document
        if document is None or self.dialog is not None:
            return False
        tracks = mix_tracks(document.project)
        if self.loader.waveforms is None or not tracks:
            self._prompts.show_error(TITLE, UNAVAILABLE if tracks else NO_AUDIO)
            return False
        self.dialog = VoiceDialog(tracks, self._window)
        self.dialog.changed.connect(self.refresh)
        self.dialog.remove_requested.connect(self._remove)
        self.dialog.finished.connect(self._closed)
        self.dialog.open()
        self.refresh()
        return True

    def refresh(self) -> None:
        """Refaz a conta com as escolhas atuais; lê antes o áudio que ainda faltar."""
        document, dialog = self._workspace.document, self.dialog
        if document is None or dialog is None or self.loader.busy:
            return  # quando a leitura em curso terminar, chama de novo
        project, settings = document.project, dialog.settings()
        self._show(None)
        reason = _missing_choice(settings)
        if reason:
            dialog.show_result(reason, False)
            return
        voices = settings.tracks(TrackRole.VOICE)
        missing = level_keys(project.timeline, voices) - self.loader.levels.keys()
        if missing:
            dialog.show_busy(READING)
            self.loader.load(project, missing, self._loaded)
            return
        try:
            mix = plan_voice_mix(project, self.loader.levels, settings)
        except DomainValidationError as error:
            dialog.show_result(str(error), False)
            return
        if mix.target_db is not None:
            dialog.show_target(mix.target_db)
        self._show(mix)
        dialog.show_result(_summary(mix, settings), mix.timeline != project.timeline)

    def _loaded(self, error: str | None) -> None:
        if error is not None and self.dialog is not None:
            self.dialog.show_result(error, False)
        else:
            self.refresh()

    def _show(self, mix: VoiceMix | None) -> None:
        self._mix = mix
        self._view.set_cut_preview(mix.lowered if mix else (), LOWERED)

    def _remove(self) -> None:
        document, dialog = self._workspace.document, self.dialog
        if document is None or dialog is None:
            return
        settings = dialog.settings()
        chosen = settings.tracks(TrackRole.VOICE) | settings.tracks(TrackRole.LOWER)
        try:
            mix = without_animation(document.project, chosen)
        except DomainValidationError as error:
            dialog.show_result(str(error), False)
            return
        if not mix.leveled_clips:
            dialog.show_result("Nenhum clipe dessas trilhas tem volume animado.", False)
            return
        dialog.reject()
        self._apply(mix, "voltar ao volume fixo", f"{_clips(mix.leveled_clips)} no volume fixo.")

    def _closed(self, result: int) -> None:
        dialog, mix = self.dialog, self._mix
        self.dialog = None
        self._show(None)
        self.loader.reset()
        if dialog is not None:
            dialog.deleteLater()
        if result and mix is not None:
            changed = mix.lowered_clips + mix.leveled_clips
            self._apply(mix, "música e voz", f"Volume ajustado em {_clips(changed)}.")

    def _apply(self, mix: VoiceMix, label: str, message: str) -> None:
        if self._workspace.apply_edit(label, lambda state: replace(state, timeline=mix.timeline)):
            self.applied.emit(f"{message} Desfazer (Ctrl+Z) volta tudo de uma vez.")


def _missing_choice(settings: MixSettings) -> str:
    if settings.duck is None and not settings.level:
        return "Marque o que fazer: abaixar a música, nivelar a voz ou os dois."
    if not settings.tracks(TrackRole.VOICE):
        return "Diga qual trilha é a voz."
    if settings.duck is not None and not settings.tracks(TrackRole.LOWER):
        return "Diga qual trilha abaixar quando há fala, ou desmarque essa parte."
    return ""


def _clips(count: int) -> str:
    return "1 clipe" if count == 1 else f"{count} clipes"


def _summary(mix: VoiceMix, settings: MixSettings) -> str:
    parts = []
    if settings.duck is not None:
        times = len(mix.lowered)
        if not times:
            parts.append("Nenhuma fala encontrada: aproxime o limite de volume de -45 dB.")
        elif not mix.lowered_clips:
            parts.append("Nenhum clipe a abaixar onde há fala.")
        else:
            parts.append(
                f"A música abaixa {times} {'vez' if times == 1 else 'vezes'}, em "
                f"{_clips(mix.lowered_clips)}."
            )
    if settings.level:
        if mix.level_range is None:
            parts.append("Nenhuma frase para nivelar.")
        else:
            low, high = mix.level_range
            parts.append(
                f"{mix.phrases} frases, hoje de {low:.0f} a {high:.0f} dB, vão para "
                f"{mix.target_db} dB."
            )
        if mix.limited:
            parts.append(f"{mix.limited} continuam mais baixas: o volume máximo é 200%.")
    if mix.skipped:
        parts.append(f"{_clips(mix.skipped)} com volume já animado: sem mudança.")
    return " ".join(parts)
