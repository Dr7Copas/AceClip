"""Monta o ``RenderPlan`` a partir do projeto (sem Qt nem FFmpeg).

A regra de qual vídeo aparece é a mesma do preview (``clip_at``), para os dois nunca
discordarem. Todos os clipes de áudio são misturados.
"""

from bisect import bisect_right
from fractions import Fraction
from itertools import pairwise
from math import floor

from app.application.use_cases.captions import placed_captions
from app.application.use_cases.preview import clip_at
from app.domain.captions import PlacedCaption
from app.domain.export.plan import (
    AudioPiece,
    CaptionCue,
    CueWord,
    OverlayCue,
    RenderError,
    RenderPlan,
    TransitionSegment,
    VideoSegment,
)
from app.domain.frame_rate import FrameRate
from app.domain.media import MediaSource
from app.domain.overlays import Overlay, OverlayKind
from app.domain.project import AceClipProject, Resolution
from app.domain.timeline import Clip, TrackKind
from app.domain.timing import frames_to_seconds


def build_render_plan(project: AceClipProject) -> RenderPlan:
    timeline = project.timeline
    total = timeline.duration
    if total == 0:
        raise RenderError("A timeline está vazia: adicione um clipe antes de exportar.")
    media = project.media_by_id
    rate = project.frame_rate
    video = tuple(segment for _start, segment in video_segments(project))
    audio = tuple(
        AudioPiece(
            media[clip.media_id],
            clip.stream_index,
            clip.source_in,
            frames_to_seconds(clip.start, rate),
            frames_to_seconds(clip.duration, rate),
            volume=clip.volume.base,
            volume_keys=clip.volume.keyframes,
            fade_in=frames_to_seconds(clip.fade_in, rate),
            fade_out=frames_to_seconds(clip.fade_out, rate),
            speed=clip.speed,
            ramp=clip.ramp,
        )
        for track in timeline.tracks
        if track.kind is TrackKind.AUDIO and not track.muted
        for clip in track.clips
    )
    return RenderPlan(
        rate,
        project.resolution.width,
        project.resolution.height,
        total,
        video,
        audio,
        captions=caption_cues(project),
        caption_style=project.caption_style,
        overlays=overlay_cues(project, total),
    )


_cues_cache: list = [None, ()]  # posições de origem, resultado


def caption_cues(project: AceClipProject) -> tuple[CaptionCue, ...]:
    """Legendas do projeto como aparecem na timeline, em quadros, na ordem de entrada
    (guardadas para o último estado, como ``placed_captions``)."""
    placed = placed_captions(project)
    if _cues_cache[0] is placed:
        return _cues_cache[1]
    cues = _cues(placed, project.timeline.duration)
    _cues_cache[:] = [placed, cues]
    return cues


def _cues(placed, total: int) -> tuple[CaptionCue, ...]:
    cues = []
    for item in sorted(placed, key=lambda p: (p.start, p.end)):
        cue = CaptionCue(
            item.start,
            item.end,
            item.caption.text,
            tuple(CueWord(w.start, w.end, w.text) for w in item.words),
            None if item.full is None else _whole_cue(item.full),
            item.caption.emphasis,
        ).shifted(0, total)
        if cue is not None:
            cues.append(cue)
    return tuple(cues)


def _whole_cue(item: PlacedCaption) -> CaptionCue:
    words = tuple(CueWord(w.start, w.end, w.text) for w in item.words)
    return CaptionCue(
        item.start, item.end, item.caption.text, words, emphasis=item.caption.emphasis
    )


def video_segments(
    project: AceClipProject,
) -> list[tuple[int, VideoSegment | TransitionSegment]]:
    """Trechos da imagem, em ordem, com o quadro em que cada um começa na timeline.

    Uma transição só acontece se os dois clipes do corte forem os que aparecem ali; se uma
    trilha de cima cobrir parte da janela, o corte fica seco."""
    timeline = project.timeline
    total = timeline.duration
    media = project.media_by_id
    rate = project.frame_rate

    edges = {0, total}
    for track in timeline.tracks:
        if track.kind is TrackKind.VIDEO and not track.hidden:
            edges.update(edge for clip in track.clips for edge in (clip.start, clip.end))

    runs: list[list] = []  # [clipe | None, início, fim]
    for start, end in pairwise(sorted(edges)):
        clip = clip_at(timeline, TrackKind.VIDEO, start, topmost=True)
        if runs and runs[-1][0] is clip:
            runs[-1][2] = end  # o mesmo clipe continua (ex.: borda de um clipe coberto)
        else:
            runs.append([clip, start, end])

    windows: dict[int, tuple[int, TransitionSegment]] = {}
    for index, (current, following) in enumerate(pairwise(runs)):
        clip, after = current[0], following[0]
        transition = clip.transition_out if clip is not None else None
        if transition is None or after is None:
            continue
        cut = clip.end
        touching = current[2] == cut and following[1] == after.start == cut
        same_track = timeline.find(clip.clip_id)[0] == timeline.find(after.clip_id)[0]
        before, beyond = transition.before_right, transition.after_left
        if not (touching and same_track):
            continue
        if current[2] - current[1] < before or following[2] - following[1] < beyond:
            continue
        current[2] -= before
        following[1] += beyond
        first = cut - before
        windows[index] = (
            first,
            TransitionSegment(
                transition.duration,
                clip_segment(media[clip.media_id], clip, first, transition.duration, rate),
                clip_segment(media[after.media_id], after, first, transition.duration, rate),
                transition.kind.value,
                transition.direction.value,
            ),
        )

    segments: list[tuple[int, VideoSegment | TransitionSegment]] = []
    for index, (clip, start, end) in enumerate(runs):
        if end > start:
            segments.append(
                (start, VideoSegment(end - start))
                if clip is None
                else (start, clip_segment(media[clip.media_id], clip, start, end - start, rate))
            )
        if index in windows:
            segments.append(windows[index])
    return segments


def clip_segment(
    source: MediaSource, clip: Clip, start: int, frames: int, rate: FrameRate
) -> VideoSegment:
    """``frames`` quadros do clipe a partir do quadro ``start`` da timeline. ``start`` pode
    cair antes do clipe (sobra usada por uma transição)."""
    offset = start - clip.start
    return VideoSegment(
        frames,
        source,
        clip.source_at(start, rate),
        offset=offset,
        clip_frames=clip.duration,
        fade_in=clip.fade_in,
        fade_out=clip.fade_out,
        speed=clip.speed,
        ramp=clip.ramp,
        brightness=clip.brightness.base,
        contrast=clip.contrast.base,
        saturation=clip.saturation.base,
        brightness_keys=clip.brightness.keyframes,
        contrast_keys=clip.contrast.keyframes,
        saturation_keys=clip.saturation.keyframes,
        zoom=clip.zoom.base,
        focus_x=clip.focus_x.base,
        focus_y=clip.focus_y.base,
        zoom_keys=clip.zoom.keyframes,
        focus_x_keys=clip.focus_x.keyframes,
        focus_y_keys=clip.focus_y.keyframes,
        effects=tuple(effect for effect in clip.effects if effect.visible),
        stack=clip.stack,
        blur_background=clip.blur_background and clip.stack is None,  # empilhado cobre a tela
    )


def overlay_cues(project: AceClipProject, total: int) -> tuple[OverlayCue, ...]:
    """Sobreposições dentro da duração do vídeo (o que passa do fim é cortado)."""
    cues = (_overlay_cue(project, overlay, total) for overlay in project.overlays)
    return tuple(cue for cue in cues if cue.start < cue.end)


def _overlay_cue(project: AceClipProject, overlay: Overlay, total: int) -> OverlayCue:
    """Um vídeo por cima que não se repete some quando o arquivo acaba."""
    end = min(overlay.end, total)
    if overlay.kind is not OverlayKind.VIDEO:
        return OverlayCue(overlay.start, end, overlay)
    source = project.media_by_id[overlay.media_id]
    if not overlay.loop:
        end = min(end, overlay.start + video_frames(source, overlay.source_in, project.frame_rate))
    return OverlayCue(overlay.start, end, overlay, source)


def video_frames(source: MediaSource, source_in: Fraction, rate: FrameRate) -> int:
    """Quadros da timeline que o arquivo ainda tem a partir de ``source_in`` (pelo menos 1)."""
    return max(1, floor((source.info.duration - source_in) * rate.as_fraction()))


def build_still_plan(project: AceClipProject, frame: int) -> RenderPlan | None:
    """Plano de um quadro só, para o preview pausado mostrar o que a exportação fará.

    None quando o quadro não precisa disso: sem transição, cor, efeito, fade, enquadramento nem
    legenda, e com a mesma proporção da tela, o player já mostra certo."""
    cues = caption_cues(project)
    last = bisect_right([c.start for c in cues], frame) if cues else 0
    showing = tuple(c for c in cues[:last] if frame < c.end)
    pictures = tuple(c for c in overlay_cues(project, frame + 1) if c.end > frame)

    def plan(segment, frames: int, index: int) -> RenderPlan:
        size = project.resolution
        origin = frame - index
        cues = (cue.shifted(origin, frames) for cue in showing)
        over = (cue.shifted(origin, frames) for cue in pictures)
        return RenderPlan(
            project.frame_rate,
            size.width,
            size.height,
            frames,
            (segment,),
            (),
            index,
            tuple(cue for cue in cues if cue is not None),
            project.caption_style,
            tuple(cue for cue in over if cue is not None),
        )

    for start, segment in video_segments(project) if project.timeline.has_clips else ():
        if isinstance(segment, TransitionSegment) and start <= frame < start + segment.frames:
            return plan(segment, segment.frames, frame - start)
    clip = clip_at(project.timeline, TrackKind.VIDEO, frame, topmost=True)
    if clip is None:  # legenda de um clipe só de áudio aparece sobre a tela preta
        return plan(VideoSegment(1), 1, 0) if showing or pictures else None
    segment = clip_segment(project.media_by_id[clip.media_id], clip, frame, 1, project.frame_rate)
    different = looks_different(segment, project.resolution) or fades_at(segment, 0, 1)
    return plan(segment, 1, 0) if different or showing or pictures else None


def looks_different(segment: VideoSegment, size: Resolution) -> bool:
    """O player mostra este trecho diferente da exportação do começo ao fim (cor, zoom ou
    posição, ou as bordas pretas de um vídeo de outra proporção). Foto ele nem abre."""
    if segment.media is None:
        return False
    if segment.media.info.is_photo:
        return True
    video = segment.media.info.video
    width, height = video.display_size if video is not None else (0, 1)
    return (
        bool(segment.brightness or segment.contrast or segment.saturation)
        or bool(segment.brightness_keys or segment.contrast_keys or segment.saturation_keys)
        or segment.framed
        or segment.stack is not None
        or segment.blur_background
        or bool(segment.effects)
        or bool(segment.ramp)  # o player só acompanha a velocidade aos saltos
        or width * size.height != height * size.width
    )


def fades_at(segment: VideoSegment, first: int, last: int) -> bool:
    """Algum dos quadros [first, last) do trecho está num fade do clipe."""
    if segment.media is None:
        return False
    start, end = segment.offset + first, segment.offset + last
    return start < segment.fade_in or segment.clip_frames - end < segment.fade_out
