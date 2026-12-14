"""Monta o ``RenderPlan`` a partir do projeto (sem Qt nem FFmpeg).

A regra de qual vídeo aparece é a mesma do preview (``clip_at``), para os dois nunca
discordarem. Todos os clipes de áudio são misturados.
"""

from itertools import pairwise

from app.application.use_cases.preview import clip_at
from app.domain.export.plan import AudioPiece, RenderError, RenderPlan, VideoSegment
from app.domain.project import AceClipProject
from app.domain.timeline import TrackKind
from app.domain.timing import frames_to_seconds


def build_render_plan(project: AceClipProject) -> RenderPlan:
    timeline = project.timeline
    total = timeline.duration
    if total == 0:
        raise RenderError("A timeline está vazia: adicione um clipe antes de exportar.")
    media = project.media_by_id
    rate = project.frame_rate

    edges = {0, total}
    for track in timeline.tracks:
        if track.kind is TrackKind.VIDEO and not track.hidden:
            edges.update(edge for clip in track.clips for edge in (clip.start, clip.end))
    ordered = sorted(edges)

    runs: list[list] = []  # [clipe | None, início, fim]
    for start, end in pairwise(ordered):
        clip = clip_at(timeline, TrackKind.VIDEO, start, topmost=True)
        if runs and runs[-1][0] is clip:
            runs[-1][2] = end  # o mesmo clipe continua (ex.: borda de um clipe coberto)
        else:
            runs.append([clip, start, end])

    video = tuple(
        VideoSegment(end - start)
        if clip is None
        else VideoSegment(
            end - start,
            media[clip.media_id],
            clip.source_in + clip.source_seconds(start - clip.start, rate),
            offset=start - clip.start,
            clip_frames=clip.duration,
            fade_in=clip.fade_in,
            fade_out=clip.fade_out,
            speed=clip.speed,
        )
        for clip, start, end in runs
    )
    audio = tuple(
        AudioPiece(
            media[clip.media_id],
            clip.stream_index,
            clip.source_in,
            frames_to_seconds(clip.start, rate),
            frames_to_seconds(clip.duration, rate),
            volume=clip.volume.base,
            fade_in=frames_to_seconds(clip.fade_in, rate),
            fade_out=frames_to_seconds(clip.fade_out, rate),
            speed=clip.speed,
        )
        for track in timeline.tracks
        if track.kind is TrackKind.AUDIO and not track.muted
        for clip in track.clips
    )
    return RenderPlan(
        rate, project.resolution.width, project.resolution.height, total, video, audio
    )
