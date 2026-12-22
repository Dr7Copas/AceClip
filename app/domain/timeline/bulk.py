"""Troca de muitos clipes de uma vez, para as automações."""

from collections.abc import Mapping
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
