"""Liga a janela "Sugestões" às contas do projeto e à leitura do som e da imagem."""

from collections.abc import Callable, Sequence
from dataclasses import dataclass, replace

from app.application.ports import FrameReader, WaveformProvider
from app.application.task_manager import TaskContext
from app.application.use_cases.auto_motion import AutoMotion, punch_moments, video_track_options
from app.application.use_cases.suggestions import (
    CutReason,
    CutSuggestion,
    CutSuggestions,
    FrameWindow,
    Impact,
    WordSuggestion,
    apply_transitions,
    cut_windows,
    find_impacts,
    impact_motion,
    impact_window,
    look,
    loud_impacts,
    suggest_transitions,
    suggest_words,
    with_words,
)
from app.application.use_cases.voice_mix import mix_tracks
from app.domain.captions import EmphasisReason
from app.domain.project import AceClipProject, ProjectState
from app.domain.timeline import Direction, TransitionKind
from app.domain.timing import frames_to_seconds
from app.ui.automation.controller import TimelineAutomation, clip_count
from app.ui.automation.suggestions_dialog import (
    SuggestionChoice,
    SuggestionKind,
    SuggestionRow,
    SuggestionsDialog,
)
from app.ui.formatting import format_clock

TITLE = "Sugestões"
NO_VIDEO = "Coloque um vídeo na timeline antes."
UNAVAILABLE = "Leitura da imagem indisponível (o FFmpeg não foi encontrado)."
LOOKING = "Olhando a imagem perto de cada momento… ({} trechos, cerca de 1 segundo cada)"
_NAMES = {TransitionKind.WHIP: "Chicote", TransitionKind.SLIDE: "Deslizar"}
_WAYS = {
    Direction.LEFT: "a esquerda",
    Direction.RIGHT: "a direita",
    Direction.UP: "cima",
    Direction.DOWN: "baixo",
}
_REASONS = {
    CutReason.BOTH: "a imagem corre para esse lado antes e depois do corte",
    CutReason.ENDING: "a imagem corre para esse lado antes do corte",
    CutReason.STARTING: "a imagem corre para esse lado depois do corte",
}


_WHY = {
    EmphasisReason.NUMBER: "número",
    EmphasisReason.SHOUT: "exclamação",
    EmphasisReason.STRONG: "palavra forte",
    EmphasisReason.LOUD: "dita mais alto",
}


@dataclass(frozen=True)
class _Words:
    chosen: tuple[WordSuggestion, ...]


class SuggestionsController(TimelineAutomation):
    READ_TITLE = "Ler som e imagem para as sugestões"
    LABEL = "sugestões"

    def __init__(
        self, waveforms: WaveformProvider | None, *shared, frames: FrameReader | None
    ) -> None:
        super().__init__(waveforms, *shared)
        self.frames = frames

    def _create(self, project: AceClipProject) -> SuggestionsDialog | None:
        videos = video_track_options(project.timeline)
        if not videos or self.frames is None:
            self._prompts.show_error(TITLE, UNAVAILABLE if videos else NO_VIDEO)
            return None
        dialog = SuggestionsDialog(
            videos, mix_tracks(project), self._window, has_captions=bool(project.captions)
        )
        dialog.go_to.connect(self._view.set_playhead)
        return dialog

    def _calculate(self, project: AceClipProject, settings: SuggestionChoice) -> None:
        if settings.kind is SuggestionKind.TRANSITIONS:
            self._transitions(project, settings)
        elif settings.kind is SuggestionKind.WORDS:
            self._words(project, settings)
        else:
            self._impacts(project, settings)

    # --- transições ---
    def _transitions(self, project: AceClipProject, settings: SuggestionChoice) -> None:
        track_id = settings.video_track_id
        if not self._frames_ready(project, cut_windows(project, track_id)):
            return
        found = suggest_transitions(project, track_id, self.loader.found)
        checked = self.dialog.show_rows([_cut_row(project, item) for item in found.found])
        chosen = [item for item in found.found if item.clip_id in checked]
        result = apply_transitions(project, track_id, chosen)
        at = {item.clip_id: item.frame for item in found.found}
        ranges = [
            (at[key] - t.before_right, at[key] + t.after_left) for key, t in result.placed.items()
        ]
        count = len(result.placed)
        message = f"Transição em {_cuts(count)}."
        self._show(result, ranges, message)
        text = _cuts_summary(found)
        if chosen:
            text += f" Marcadas: {message.lower()[:-1]}."
        if result.refused:
            text += (
                f" Em {_cuts(len(result.refused))} não cabe: falta gravação além da borda "
                "ou espaço no clipe."
            )
        self.dialog.show_result(text, result.timeline != project.timeline)

    # --- impactos ---
    def _impacts(self, project: AceClipProject, settings: SuggestionChoice) -> None:
        if not self._levels_ready(project, {settings.sound_track_id}):
            return
        track_id = settings.video_track_id
        moments = loud_impacts(
            project, self.loader.levels, track_id, settings.sound_track_id,
            settings.above_db, settings.interval_ms,
        )  # fmt: skip
        windows = [impact_window(project, track_id, frame) for frame, _db in moments]
        if not self._frames_ready(project, [w for w in windows if w is not None]):
            return
        found = find_impacts(project, track_id, moments, settings.above_db, self.loader.found)
        checked = self.dialog.show_rows([_impact_row(project, item) for item in found])
        chosen = [
            (item.frame, impact_motion(item, settings.force))
            for item in found
            if item.key in checked
        ]
        result = punch_moments(project, track_id, chosen, settings.replace_animated)
        self._show(result, result.ranges, f"Impacto em {_moments(result.loud)}.")
        self.dialog.show_result(
            _impacts_summary(found, result), result.timeline != project.timeline
        )

    # --- palavras ---
    def _words(self, project: AceClipProject, settings: SuggestionChoice) -> None:
        voice = settings.sound_track_id
        # sem FFmpeg ou sem trilha de voz, valem só as regras do texto
        if voice and self.loader.waveforms and not self._levels_ready(project, {voice}):
            return
        found = suggest_words(project, self.loader.levels, voice)
        checked = self.dialog.show_rows([_word_row(project, item) for item in found.found])
        chosen = [item for item in found.found if item.caption.caption_id in checked]
        message = f"{_words(len(chosen))} em destaque."
        self._show(_Words(tuple(chosen)), [(i.start, i.end) for i in chosen], message)
        text = f"{len(found.found)} de {_captions(found.captions)} com sugestão."
        if found.marked:
            text += f" {_captions(found.marked)} com palavra já marcada: sem mudança."
        self.dialog.show_result(text, bool(chosen))

    def _change(self, result) -> Callable[[ProjectState], ProjectState]:
        if isinstance(result, _Words):
            return lambda state: replace(state, captions=with_words(state.captions, result.chosen))
        return super()._change(result)

    def _frames_ready(self, project: AceClipProject, windows: Sequence[FrameWindow]) -> bool:
        """``False`` se começou a ler o que falta (a conta é refeita no fim)."""
        missing = [w for w in dict.fromkeys(windows) if w not in self.loader.found]
        if not missing:
            return True
        self.dialog.show_busy(LOOKING.format(len(missing)))
        reader = self.frames

        def work(context: TaskContext) -> dict:
            return look(
                reader, project, missing, context.raise_if_cancelled, context.report_progress
            )

        self.loader.run(work, self._loaded, self.dialog.show_progress)
        return False


def _word_row(project: AceClipProject, item: WordSuggestion) -> SuggestionRow:
    text = " ".join(item.caption.text.split())
    text = f"{_clock(project, item.start)}  “{item.found.word}” ({_WHY[item.found.reason]}): {text}"
    return SuggestionRow(item.caption.caption_id, item.start, text)


def _words(count: int) -> str:
    return "1 palavra" if count == 1 else f"{count} palavras"


def _captions(count: int) -> str:
    return "1 legenda" if count == 1 else f"{count} legendas"


def _cut_row(project: AceClipProject, item: CutSuggestion) -> SuggestionRow:
    text = (
        f"{_clock(project, item.frame)}  {_NAMES[item.kind]} para {_WAYS[item.direction]}: "
        f"{_REASONS[item.reason]}"
    )
    if item.replaces:
        text += " (troca a transição que já está ali)"
    return SuggestionRow(item.clip_id, item.frame, text, not item.replaces)


def _impact_row(project: AceClipProject, item: Impact) -> SuggestionRow:
    effect = "Zoom com tremida" if item.strong else "Zoom leve"
    why = f"som {item.above_db:.0f} dB acima do normal"
    if item.visual:
        why += " e a imagem muda de repente"
    text = f"{_clock(project, item.frame)}  {effect}: {why}"
    return SuggestionRow(item.key, item.frame, text)


def _clock(project: AceClipProject, frame: int) -> str:
    return format_clock(frames_to_seconds(frame, project.frame_rate))


def _cuts(count: int) -> str:
    return "1 corte" if count == 1 else f"{count} cortes"


def _moments(count: int) -> str:
    return "1 momento" if count == 1 else f"{count} momentos"


def _cuts_summary(found: CutSuggestions) -> str:
    if not found.cuts:
        return "Não há cortes nessa trilha: encoste os clipes uns nos outros."
    parts = [f"{len(found.found)} de {_cuts(found.cuts)} com sugestão."]
    if found.unclear:
        parts.append(f"Em {_cuts(found.unclear)}, sem movimento claro: melhor o corte seco.")
    if found.continuous:
        parts.append(f"Em {_cuts(found.continuous)}, a mesma cena continua.")
    return " ".join(parts)


def _impacts_summary(found: Sequence[Impact], result: AutoMotion) -> str:
    if not found:
        return "Nenhum som se destaca tanto. Diminua o limite em dB para achar mais."
    strong = sum(item.strong for item in found)
    parts = [f"{_moments(len(found))}, {strong} forte(s). Marcados: {_moments(result.loud)}."]
    if result.hurried:
        parts.append(f"{_moments(result.hurried)} sem espaço antes do seguinte ou do corte.")
    if result.limited:
        parts.append(f"Em {result.limited}, o zoom parou no máximo de 400%.")
    if result.skipped:
        parts.append(f"{clip_count(result.skipped)} com enquadramento já animado: sem mudança.")
    return " ".join(parts)
