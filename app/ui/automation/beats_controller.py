"""Liga a janela "Batidas da música" à análise (em background), à timeline e ao projeto."""

from collections.abc import Callable
from dataclasses import dataclass, replace

from app.application.ports import MusicAnalyzer
from app.application.task_manager import TaskContext
from app.application.use_cases.auto_motion import video_track_options
from app.application.use_cases.beat_cuts import BeatCuts, plan_beat_cuts
from app.application.use_cases.beats import SongBeats, song_options
from app.domain.music import BeatCorrection
from app.domain.project import AceClipProject, ProjectState
from app.domain.timeline import Timeline
from app.ui.automation.beats_dialog import BeatsChoice, BeatsDialog
from app.ui.automation.beats_session import BeatSession
from app.ui.automation.controller import TimelineAutomation
from app.ui.automation.levels import BackgroundCache
from app.ui.tasks import TaskRunner

TITLE = "Batidas da música"
NO_MUSIC = "Coloque uma música na timeline antes."
UNAVAILABLE = "Leitura da música indisponível (o FFmpeg não foi encontrado)."
READING = "Ouvindo a música… (só na primeira vez)"
NOTHING_HEARD = "Não achei batidas neste som. Se souber o andamento, digite em BPM."
OUTSIDE = "Nenhuma batida cai no trecho da música que está na timeline."


@dataclass(frozen=True)
class _Applied:
    timeline: Timeline
    media_id: str
    song: SongBeats
    correction: BeatCorrection


class BeatsController(TimelineAutomation):
    LABEL = "batidas da música"

    def __init__(self, *shared, analyzer: MusicAnalyzer | None, session: BeatSession) -> None:
        super().__init__(*shared)
        self.analyzer = analyzer
        self.session = session

    def _make_loader(self, waveforms, runner: TaskRunner) -> BackgroundCache:
        return BackgroundCache(runner, "Ler batidas da música")

    def _create(self, project: AceClipProject) -> BeatsDialog | None:
        songs = song_options(project)
        if self.analyzer is None or not songs:
            self._prompts.show_error(TITLE, UNAVAILABLE if songs else NO_MUSIC)
            return None
        self.loader.found |= {
            (media_id, song.stream_index): song.music
            for media_id, song in self.session.songs.items()
        }
        corrections = {c.media_id: c for c in project.beat_corrections}
        return BeatsDialog(
            songs, video_track_options(project.timeline), corrections, self.session.songs,
            self._window,
        )  # fmt: skip

    def _calculate(self, project: AceClipProject, settings: BeatsChoice) -> None:
        option = settings.song
        music = self.loader.found.get((option.media_id, option.stream_index))
        if music is None:
            self.dialog.show_busy(READING)
            self._read(project, option)
            return
        self.dialog.show_music(music)
        correction = settings.correction
        if not music.beats_ms and correction.bpm_milli is None:
            self.session.refresh()
            self.dialog.show_result(NOTHING_HEARD, False)
            return
        song = SongBeats(option.stream_index, music, settings.every, settings.first)
        songs = {**self.session.songs, option.media_id: song}
        only_this = self.session.show({option.media_id: song}, correction)
        frames = self.session.show(songs, correction)
        if not only_this:
            self.dialog.show_result(OUTSIDE, False)
            return
        text = f"{_beats(len(only_this))} na timeline."
        timeline, ranges = project.timeline, ()
        if settings.cuts_track_id is not None:
            cuts = plan_beat_cuts(project, frames, settings.cuts_track_id, settings.distance_ms)
            timeline, ranges = cuts.timeline, cuts.ranges
            text = f"{text} {_summary(cuts)}"
        self._show(_Applied(timeline, option.media_id, song, correction), ranges, text)
        self.dialog.show_result(text, True)

    def _read(self, project: AceClipProject, option) -> None:
        analyzer, source = self.analyzer, project.media_by_id[option.media_id]

        def work(context: TaskContext) -> dict:
            music = analyzer.analyze(source, option.stream_index, context.raise_if_cancelled)
            return {(option.media_id, option.stream_index): music}

        self.loader.run(work, self._loaded)

    def _change(self, result: _Applied) -> Callable[[ProjectState], ProjectState]:
        def change(state: ProjectState) -> ProjectState:
            others = [c for c in state.beat_corrections if c.media_id != result.media_id]
            if not result.correction.neutral:
                others.append(result.correction)
            corrections = tuple(sorted(others, key=lambda c: c.media_id))
            return replace(state, timeline=result.timeline, beat_corrections=corrections)

        return change

    def _closed(self, accepted: int) -> None:
        if accepted and self._result is not None:
            self.session.songs[self._result.media_id] = self._result.song
        super()._closed(accepted)
        self.session.refresh()

    def _apply(self, change, label: str, message: str) -> None:
        state = self._workspace.document.project.state()
        if change(state) == state:  # só mostrou as linhas: não há o que desfazer
            self.applied.emit(message)
        else:
            super()._apply(change, label, message)

    def _remove(self) -> None:
        self.session.hide()
        self.dialog.reject()
        self.applied.emit("Batidas escondidas.")


def _beats(count: int) -> str:
    return "1 batida" if count == 1 else f"{count} batidas"


def _cuts(count: int, one: str, many: str) -> str:
    return f"1 corte {one}" if count == 1 else f"{count} cortes {many}"


def _summary(cuts: BeatCuts) -> str:
    parts = [f"{_cuts(cuts.moved, 'anda', 'andam')} até a batida"]
    if cuts.already:
        parts.append(f"{_cuts(cuts.already, 'já está', 'já estão')} em cima")
    if cuts.far:
        parts.append(f"{_cuts(cuts.far, 'fica', 'ficam')} sem batida perto")
    if cuts.stuck:
        parts.append(
            f"{_cuts(cuts.stuck, 'fica', 'ficam')} onde está, por falta de sobra no arquivo ou "
            "de espaço"
        )
    if not (cuts.moved or cuts.already or cuts.far or cuts.stuck):
        return "Não há cortes nessa trilha."
    return "; ".join(parts) + "."
