"""Liga a janela "Sons nos cortes" à biblioteca (arquivos lidos em background) e ao projeto."""

from collections.abc import Callable

from app.application.task_manager import TaskContext
from app.application.use_cases import LibraryUseCases, MediaImporter
from app.application.use_cases.auto_motion import video_track_options
from app.application.use_cases.cut_sounds import (
    ChosenSound,
    CutRule,
    CutSounds,
    SoundPlan,
    plan_cut_sounds,
    without_sounds,
)
from app.domain.errors import DomainValidationError
from app.domain.library import LibraryError, LibraryItem, LibraryKind
from app.domain.preferences import path_key
from app.domain.project import AceClipProject, ProjectState
from app.domain.timeline import Timeline
from app.ui.automation.controller import TimelineAutomation, clip_count
from app.ui.automation.levels import BackgroundCache
from app.ui.automation.sound_dialog import SoundDialog
from app.ui.library.controller import Audition
from app.ui.tasks import TaskRunner

TITLE = "Sons nos cortes"
NO_VIDEO = "Coloque um vídeo na timeline antes."


class CutSoundsController(TimelineAutomation):
    READ_TITLE = "Ler sons da biblioteca"
    LABEL = "sons nos cortes"
    REMOVE_LABEL = "tirar sons"
    NOTHING_TO_REMOVE = "Os sons marcados não estão na timeline."

    def __init__(self, *shared, library: LibraryUseCases, importer: MediaImporter) -> None:
        super().__init__(*shared)
        self.library = library
        self.importer = importer
        self.make_audition: Callable = Audition
        self._audition = None
        self._items: dict[str, LibraryItem] = {}

    def _make_loader(self, waveforms, runner: TaskRunner) -> BackgroundCache:
        return BackgroundCache(runner, self.READ_TITLE)

    def _create(self, project: AceClipProject) -> SoundDialog | None:
        videos = video_track_options(project.timeline)
        reason = None if videos else NO_VIDEO
        reason = reason or self.library.unavailable_reason
        if reason is None and not self.importer.available:
            reason = self.importer.unavailable_reason or "Importação indisponível."
        if reason:
            self._prompts.show_error(TITLE, reason)
            return None
        items = [i for i in self.library.items(LibraryKind.SOUND) if not self.library.missing(i)]
        self._items = {item.item_id: item for item in items}
        dialog = SoundDialog(
            videos,
            items,
            self.library.favorites(),
            self._in_use(project),
            self._window,
            has_beats=bool(self.beat_frames()),
        )
        dialog.listen_requested.connect(self._listen)
        dialog.finished.connect(lambda _result: self._stop())
        return dialog

    def _calculate(self, project: AceClipProject, settings: SoundPlan) -> None:
        chosen = [self._items[item_id] for item_id in self.dialog.chosen]
        if not chosen:
            self.dialog.show_result("Marque pelo menos um som.", False)
            return
        if settings.cuts is CutRule.NONE and not (settings.on_markers or settings.on_beats):
            self.dialog.show_result(
                "Escolha onde: nos cortes, nos marcadores ou nas batidas.", False
            )
            return
        missing = [item for item in chosen if item.item_id not in self.loader.found]
        if missing:
            self.dialog.show_busy("Lendo os sons…")
            self._read(missing)
            return
        sounds = [
            ChosenSound(item.name, self.loader.found[item.item_id], item.sync_seconds)
            for item in chosen
        ]
        result = plan_cut_sounds(project, sounds, settings, self.beat_frames())
        placed = f"{result.placed} {'som posto' if result.placed == 1 else 'sons postos'}."
        self._show(result, result.ranges, placed)
        self.dialog.show_result(_summary(result), result.timeline != project.timeline)

    def _read(self, items: list[LibraryItem]) -> None:
        library, importer = self.library, self.importer

        def work(context: TaskContext) -> dict:
            found = {}
            for item in items:
                context.raise_if_cancelled()
                batch = importer.read(
                    [library.file_for(item)], check_cancelled=context.raise_if_cancelled
                )
                if batch.failures:
                    raise DomainValidationError(f"“{item.name}”: {batch.failures[0].message}")
                found[item.item_id] = batch.sources[0]
            return found

        self.loader.run(work, self._loaded)

    def _change(self, result: CutSounds) -> Callable[[ProjectState], ProjectState]:
        return result.applied_to

    def _fixed(self, project: AceClipProject, _settings: SoundPlan) -> tuple[Timeline, str]:
        known = [self.library.known_path(self._items[item_id]) for item_id in self.dialog.chosen]
        paths = [path for path in known if path is not None]
        result = without_sounds(project, paths)
        return result.timeline, f"{clip_count(result.removed)} fora da timeline."

    def _in_use(self, project: AceClipProject) -> set[str]:
        placed = {clip.media_id for clip in project.timeline.clips()}
        paths = {path_key(s.path) for s in project.media if s.media_id in placed}
        return {
            item.item_id
            for item in self._items.values()
            if (path := self.library.known_path(item)) is not None and path_key(path) in paths
        }

    def _listen(self, item_id: str) -> None:
        if not item_id:
            self._stop()
            return
        try:
            path = self.library.file_for(self._items[item_id])
        except LibraryError as error:
            self.dialog.show_result(str(error), False)
            return
        if self._audition is None:
            self._audition = self.make_audition(self._stopped, self)
        self._audition.play(path)
        self.dialog.set_listening(True)

    def _stop(self) -> None:
        if self._audition is not None:
            self._audition.stop()

    def _stopped(self) -> None:
        if self.dialog is not None:
            self.dialog.set_listening(False)


def _summary(result: CutSounds) -> str:
    if result.placed:
        parts = [f"{result.placed} {'som' if result.placed == 1 else 'sons'} numa trilha nova."]
    elif result.kept:
        parts = []
    else:
        parts = ["Nenhum momento encontrado."] if not result.crowded else []
    if result.removed:
        parts.append(f"{clip_count(result.removed)} de antes saem.")
    if result.kept:
        kept = "1 momento já tem" if result.kept == 1 else f"{result.kept} momentos já têm"
        parts.append(f"{kept} um destes sons: sem mudança.")
    if result.crowded:
        crowded = "1 momento fica" if result.crowded == 1 else f"{result.crowded} momentos ficam"
        parts.append(f"{crowded} sem som pelo tempo mínimo entre sons.")
    if result.shortened:
        cut = (
            "1 som foi encurtado"
            if result.shortened == 1
            else (f"{result.shortened} sons foram encurtados")
        )
        parts.append(f"{cut} para não se misturar com o vizinho.")
    return " ".join(parts)
