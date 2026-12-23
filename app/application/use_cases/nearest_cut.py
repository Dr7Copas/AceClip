"""O corte em que o botão "Transições…" trabalha."""

from itertools import pairwise

from app.domain.timeline import Timeline, TrackKind


def nearest_cut(timeline: Timeline, frame: int, selected: str | None) -> str | None:
    """O clipe de antes do corte (dois vídeos encostados) mais perto do cursor: entre os do
    clipe selecionado, se ele tiver algum; senão entre todos. ``None``: não há corte."""
    cuts = [
        (left, right)
        for track in timeline.tracks
        if track.kind is TrackKind.VIDEO and not track.locked
        for left, right in pairwise(track.clips)
        if left.end == right.start
    ]
    group: set[str] = set()
    if selected is not None and any(c.clip_id == selected for c in timeline.clips()):
        group = {c.clip_id for c in timeline.group(selected)}
    mine = [cut for cut in cuts if any(clip.clip_id in group for clip in cut)]
    best = min(mine or cuts, key=lambda cut: abs(cut[0].end - frame), default=None)
    return None if best is None else best[0].clip_id
