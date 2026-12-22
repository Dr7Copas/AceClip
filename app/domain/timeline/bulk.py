"""Cortes de uma trilha e troca de muitos clipes de uma vez, para as automações."""

from collections.abc import Mapping, Sequence
from dataclasses import replace

from app.domain.timeline.model import Clip, Timeline, TimelineError
from app.domain.timeline.ripple import track_name


def with_clips(timeline: Timeline, changes: Mapping[str, Clip]) -> Timeline:
    """Troca os clipes por ID e valida uma vez só. Recusa se um deles está em trilha travada."""
    tracks = []
    for track in timeline.tracks:
        if not any(clip.clip_id in changes for clip in track.clips):
            tracks.append(track)
            continue
        if track.locked:
            name = track_name(timeline, track.track_id)
            raise TimelineError(
                f"A trilha {name} está travada e teria de mudar. Destrave-a para continuar."
            )
        clips = tuple(changes.get(clip.clip_id, clip) for clip in track.clips)
        tracks.append(replace(track, clips=clips))
    return Timeline(tuple(tracks))


def cut_frames(clips: Sequence[Clip], transition: bool | None = None) -> list[int]:
    """Onde um clipe da trilha encosta no seguinte. ``transition``: só os cortes com (ou só os
    sem) transição."""
    left = {clip.end: clip for clip in clips}
    return [
        clip.start
        for clip in clips
        if clip.start in left
        and (transition is None or (left[clip.start].transition_out is not None) == transition)
    ]
