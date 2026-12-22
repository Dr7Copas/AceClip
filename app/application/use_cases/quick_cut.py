"""Cortes rápidos: tirar o começo ou o fim do clipe sob o cursor, ou o clipe todo, e juntar.

No vídeo principal o corte tira **tempo**: todas as trilhas acompanham (``plan_range_cut``).
Um clipe por cima de outro vídeo, ou um áudio solto (música), muda sozinho: fechar o espaço
cortaria o vídeo de baixo, que o usuário não escolheu.
"""

from collections.abc import Callable
from dataclasses import dataclass, replace
from enum import StrEnum

from app.application.commands.timeline import DeleteClip, TrimClipEnd, TrimClipStart
from app.application.use_cases.silence_cut import RangeCut, plan_range_cut
from app.domain.project import AceClipProject, ProjectState
from app.domain.timeline import Clip, Timeline, TimelineError, TrackKind


class QuickCutKind(StrEnum):
    LEFT = "left"  # do começo do clipe até o cursor
    RIGHT = "right"  # do cursor até o fim do clipe
    WHOLE = "whole"


LABELS = {
    QuickCutKind.LEFT: "apagar à esquerda",
    QuickCutKind.RIGHT: "apagar à direita",
    QuickCutKind.WHOLE: "apagar e juntar",
}


@dataclass(frozen=True)
class QuickCut:
    change: Callable[[ProjectState], ProjectState]
    playhead: int  # onde o cursor fica depois
    closed: RangeCut | None  # ``None``: só o clipe mudou, o resto ficou no lugar


def quick_cut_target(timeline: Timeline, frame: int, selected: str | None) -> Clip | None:
    """O clipe selecionado, se o cursor está dentro dele; senão o do vídeo principal; senão o
    primeiro das outras trilhas."""

    def inside(clip: Clip) -> bool:
        return clip.start < frame < clip.end

    clips = [clip for track in timeline.tracks for clip in track.clips if inside(clip)]
    chosen = next((clip for clip in clips if clip.clip_id == selected), None)
    if chosen is not None:
        return chosen
    return next((c for c in clips if c.kind is TrackKind.VIDEO), clips[0] if clips else None)


def plan_quick_cut(
    project: AceClipProject, clip_id: str, kind: QuickCutKind, frame: int
) -> QuickCut:
    """Levanta ``TimelineError`` (cursor fora do clipe, trilha travada)."""
    timeline = project.timeline
    _, clip = timeline.find(clip_id)
    if kind is not QuickCutKind.WHOLE and not clip.start < frame < clip.end:
        raise TimelineError("O cursor precisa estar dentro do clipe")
    start = frame if kind is QuickCutKind.RIGHT else clip.start
    end = frame if kind is QuickCutKind.LEFT else clip.end
    if _is_main(timeline, clip, start, end):
        cut = plan_range_cut(project, [(start, end)])
        return QuickCut(cut.applied_to, start, cut)
    command = {
        QuickCutKind.LEFT: lambda: TrimClipStart(clip_id, frame),
        QuickCutKind.RIGHT: lambda: TrimClipEnd(clip_id, frame),
        QuickCutKind.WHOLE: lambda: DeleteClip(clip_id),
    }[kind]()
    result = command.apply(project)
    return QuickCut(lambda state: replace(state, timeline=result), frame, None)


def _is_main(timeline: Timeline, clip: Clip, start: int, end: int) -> bool:
    """O grupo tem vídeo, e nenhum outro vídeo está por baixo dele nesse trecho."""
    group = {member.clip_id for member in timeline.group(clip.clip_id)}
    for track in timeline.tracks:  # a primeira trilha de vídeo é a de baixo
        if track.kind is not TrackKind.VIDEO:
            continue
        if any(member.clip_id in group for member in track.clips):
            return True
        if any(other.start < end and other.end > start for other in track.clips):
            return False
    return False
