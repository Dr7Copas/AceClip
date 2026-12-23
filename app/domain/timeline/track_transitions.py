"""A mesma transição em todos os cortes de uma trilha de vídeo (ou nenhuma), num passo só.
Cortes sem espaço nos clipes ou sem sobra do arquivo além da borda ficam como estavam."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace

from app.domain.frame_rate import FrameRate
from app.domain.media import MediaSource
from app.domain.timeline.adjustments import Transition
from app.domain.timeline.model import (
    Clip,
    Timeline,
    TimelineError,
    TrackKind,
    _check_handles,
    drop_invalid_transitions,
)

LOCKED = "A trilha está travada"


@dataclass(frozen=True)
class TrackTransitions:
    timeline: Timeline
    cuts: int  # cortes (clipes encostados) na trilha
    changed: int  # cortes que ficaram com a transição pedida (ou sem nenhuma)
    skipped: int  # cortes em que ela não coube
    dropped: int = 0  # desses, os que perderam a transição antiga (deixou de caber)


def set_track_transitions(
    timeline: Timeline,
    clip_id: str,
    transition: Transition | None,
    media: Mapping[str, MediaSource],
    frame_rate: FrameRate,
) -> TrackTransitions:
    """Na trilha de vídeo do clipe (selecionar o áudio vale para o vídeo vinculado)."""
    video = next((c for c in timeline.group(clip_id) if c.kind is TrackKind.VIDEO), None)
    if video is None:
        raise TimelineError("Esse clipe não tem imagem")
    track = timeline.find(video.clip_id)[0]
    if track.locked:
        raise TimelineError(LOCKED)
    clips = list(track.clips)
    cuts = [i for i in range(len(clips) - 1) if clips[i].end == clips[i + 1].start]
    if not cuts:
        raise TimelineError("Não há cortes nessa trilha: encoste os clipes uns nos outros")
    changed = skipped = 0
    for index in cuts:
        if transition is None:
            changed += clips[index].transition_out is not None
            clips[index] = replace(clips[index], transition_out=None)
            continue
        trial = [*clips[:index], replace(clips[index], transition_out=transition)]
        trial.append(replace(clips[index + 1], transition_out=None))  # a de saída vem depois
        if _fits(tuple(trial), media, frame_rate):
            clips[index] = trial[index]
            changed += 1
        else:
            skipped += 1
    # cada corte foi conferido com a transição que entra nele já decidida: as aplicadas
    # continuam cabendo; só uma antiga num corte pulado pode deixar de caber
    ordered = drop_invalid_transitions(tuple(clips))
    dropped = sum(
        1
        for old, new in zip(clips, ordered, strict=True)
        if old.transition_out != new.transition_out
    )
    if transition is not None:
        skipped = len(cuts) - changed
    rebuilt = Timeline(
        tuple(replace(t, clips=ordered) if t is track else t for t in timeline.tracks)
    )
    return TrackTransitions(rebuilt, len(cuts), changed, skipped, dropped)


@dataclass(frozen=True)
class CutTransitions:
    timeline: Timeline
    placed: dict[str, Transition]  # por clipe da esquerda
    refused: tuple[str, ...]  # cortes em que nenhuma coube


def set_cut_transitions(
    timeline: Timeline,
    track_id: str,
    wanted: Mapping[str, Sequence[Transition]],
    media: Mapping[str, MediaSource],
    frame_rate: FrameRate,
) -> CutTransitions:
    """Uma transição própria em cada corte (pelo clipe da esquerda): a primeira das opções que
    couber sem tirar as dos outros cortes. Onde nenhuma cabe, o corte fica como estava."""
    track = next((t for t in timeline.tracks if t.track_id == track_id), None)
    if track is None or not wanted:
        return CutTransitions(timeline, {}, ())
    if track.locked:
        raise TimelineError(LOCKED)
    clips = list(track.clips)
    placed: dict[str, Transition] = {}
    refused = []
    for index, clip in enumerate(clips[:-1]):
        for transition in wanted.get(clip.clip_id, ()):
            trial = [*clips[:index], replace(clip, transition_out=transition), *clips[index + 1 :]]
            near = tuple(trial[max(0, index - 1) : index + 3])
            # a janela não vê o clipe depois do último: a saída dele não entra na comparação
            if drop_invalid_transitions(near)[:-1] == near[:-1] and _has_handles(
                clip, clips[index + 1], transition, media, frame_rate
            ):
                clips = trial
                placed[clip.clip_id] = transition
                break
        else:
            if clip.clip_id in wanted:
                refused.append(clip.clip_id)
    rebuilt = Timeline(
        tuple(replace(t, clips=tuple(clips)) if t is track else t for t in timeline.tracks)
    )
    return CutTransitions(rebuilt, placed, tuple(refused))


def _has_handles(left, right, transition, media, rate) -> bool:
    try:
        _check_handles(replace(left, transition_out=transition), right, media, rate)
    except TimelineError:
        return False
    return True


def _fits(clips: tuple[Clip, ...], media: Mapping[str, MediaSource], rate: FrameRate) -> bool:
    # só o corte em teste: uma antiga mais atrás que deixou de caber sai no fim, sem
    # impedir este
    if drop_invalid_transitions(clips)[-2] != clips[-2]:
        return False
    return _has_handles(clips[-2], clips[-1], clips[-2].transition_out, media, rate)
