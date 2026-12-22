"""Liga a janela "Cortar silêncios" à leitura do áudio (em background) e ao projeto."""

from fractions import Fraction

from PySide6.QtCore import QObject, Signal
from PySide6.QtWidgets import QWidget

from app.application.ports import UserPrompts, WaveformProvider
from app.application.use_cases import Workspace
from app.application.use_cases.silence_cut import (
    RangeCut,
    audio_track_options,
    find_silent_ranges,
    level_keys,
    plan_range_cut,
)
from app.domain.errors import DomainValidationError
from app.domain.timing import frames_to_seconds
from app.ui.automation.levels import READING, LevelLoader
from app.ui.automation.silence_dialog import SilenceDialog
from app.ui.formatting import format_duration
from app.ui.tasks import TaskRunner
from app.ui.timeline.widget import TimelineWidget

TITLE = "Cortar silêncios"
UNAVAILABLE = "Leitura de áudio indisponível (o FFmpeg não foi encontrado)."
NO_AUDIO = "Coloque na timeline uma gravação com som antes de cortar os silêncios."
NOTHING_FOUND = (
    "Nenhuma pausa encontrada com essas escolhas. Aproxime o limite de zero, diminua a pausa "
    "mínima ou deixe marcada só a faixa da voz."
)


class SilenceController(QObject):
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
        self.loader = LevelLoader(waveforms, runner, "Ler áudio para cortar silêncios")
        self._workspace = workspace
        self._view = view
        self._prompts = prompts
        self._window = window
        self._cut: RangeCut | None = None
        self.dialog: SilenceDialog | None = None

    def open(self) -> bool:
        document = self._workspace.document
        if document is None or self.dialog is not None:
            return False
        tracks = audio_track_options(document.project.timeline)
        if self.loader.waveforms is None or not tracks:
            self._prompts.show_error(TITLE, UNAVAILABLE if tracks else NO_AUDIO)
            return False
        self.dialog = SilenceDialog(tracks, self._view.selected_id is not None, self._window)
        self.dialog.changed.connect(self.refresh)
        self.dialog.finished.connect(self._closed)
        self.dialog.open()
        self.refresh()
        return True

    def refresh(self) -> None:
        """Refaz a conta com as escolhas atuais; lê antes o áudio que ainda faltar."""
        document, dialog = self._workspace.document, self.dialog
        if document is None or dialog is None or self.loader.busy:
            return  # quando a leitura em curso terminar, chama de novo
        project, choice = document.project, dialog.choice()
        self._show(None)
        if not choice.track_ids:
            dialog.show_result("Marque pelo menos uma trilha para ouvir.", False)
            return
        missing = level_keys(project.timeline, choice.track_ids) - self.loader.levels.keys()
        if missing:
            dialog.show_busy(READING)
            self.loader.load(project, missing, self._loaded)
            return
        within = None
        if choice.only_selected and self._view.selected_id is not None:
            _, clip = project.timeline.find(self._view.selected_id)
            within = (clip.start, clip.end)
        ranges = find_silent_ranges(
            project.timeline,
            project.frame_rate,
            self.loader.levels,
            choice.track_ids,
            choice.settings,
            within,
        )
        if not ranges:
            dialog.show_result(NOTHING_FOUND, False)
            return
        cut_tracks = set(choice.track_ids)
        if choice.cut_other_audio:
            cut_tracks |= dialog.track_checks.keys()
        try:
            cut = plan_range_cut(project, ranges, cut_tracks, soften=choice.soften)
        except DomainValidationError as error:
            dialog.show_result(str(error), False)
            return
        if not cut.timeline.has_clips:
            dialog.show_result("Com essas escolhas o vídeo inteiro seria cortado.", False)
            return
        self._show(cut)
        rate = project.frame_rate
        dialog.show_result(
            f"{_cuts(cut)}: saem {_length(frames_to_seconds(cut.removed_frames, rate))}. O vídeo "
            f"passa de {format_duration(frames_to_seconds(project.timeline.duration, rate))} para "
            f"{format_duration(frames_to_seconds(cut.timeline.duration, rate))}."
            + losses_text(cut),
            True,
        )

    def _loaded(self, error: str | None) -> None:
        if error is not None and self.dialog is not None:
            self.dialog.show_result(error, False)
        else:
            self.refresh()

    def _show(self, cut: RangeCut | None) -> None:
        self._cut = cut
        self._view.set_cut_preview(cut.ranges if cut else ())

    def _closed(self, result: int) -> None:
        dialog, cut = self.dialog, self._cut
        self.dialog = None
        self._show(None)
        self.loader.reset()
        if dialog is not None:
            dialog.deleteLater()
        if (
            result
            and cut is not None
            and self._workspace.apply_edit("cortar silêncios", cut.applied_to)
        ):
            self.applied.emit(f"{_cuts(cut)}. Desfazer (Ctrl+Z) volta tudo de uma vez.")


def _cuts(cut: RangeCut) -> str:
    count = len(cut.ranges)
    return "1 pausa cortada" if count == 1 else f"{count} pausas cortadas"


def _length(seconds: Fraction) -> str:
    if seconds < 60:
        return f"{float(seconds):.1f}".replace(".", ",") + " s"
    return format_duration(seconds)


def losses_text(cut: RangeCut) -> str:
    lost = [
        f"{count} {one if count == 1 else many}"
        for count, one, many in (
            (cut.lost_transitions, "transição", "transições"),
            (cut.lost_sounds, "áudio solto", "áudios soltos"),
            (cut.lost_overlays, "texto ou imagem", "textos ou imagens"),
        )
        if count
    ]
    return f" Também saem, por ficarem sem lugar: {', '.join(lost)}." if lost else ""
