"""Troca do formato da tela (ex.: 16:9 → 9:16): o que acontece com o enquadramento."""

from collections.abc import Mapping
from dataclasses import replace

from app.domain.media import MediaSource
from app.domain.timeline.adjustments import CENTER_FOCUS, FIT_ZOOM, AnimatedValue, cover_zoom
from app.domain.timeline.model import Timeline, TrackKind

Size = tuple[int, int]


def fill_canvas(
    timeline: Timeline, media: Mapping[str, MediaSource], old: Size, new: Size
) -> Timeline:
    """ "Preencher a tela" ao trocar o formato: cada clipe de vídeo que mostrava a imagem
    inteira (zoom 100%) ou cobrindo a tela antiga passa a cobrir a nova.

    Zoom animado ou escolhido à mão fica como está (o % é sobre o encaixe, então muda de
    efeito com a proporção). O foco é mantido. Trilhas travadas não mudam."""
    tracks = []
    for track in timeline.tracks:
        if track.kind is not TrackKind.VIDEO or track.locked:
            tracks.append(track)
            continue
        clips = []
        for clip in track.clips:
            video = media[clip.media_id].info.video
            # empilhado e fundo borrado já preenchem a tela, em qualquer formato
            filled = clip.stack is not None or clip.blur_background
            if video is None or clip.zoom.animated or filled:
                clips.append(clip)
                continue
            size = video.display_size
            if clip.zoom.base in (FIT_ZOOM.base, cover_zoom(*size, *old)):
                clip = replace(clip, zoom=AnimatedValue(cover_zoom(*size, *new)))
            clips.append(clip)
        tracks.append(replace(track, clips=tuple(clips)))
    return Timeline(tuple(tracks))


def cover_clips(
    timeline: Timeline, media: Mapping[str, MediaSource], size: Size, clip_ids: set[str]
) -> Timeline:
    """Os clipes de vídeo ``clip_ids`` cobrem a tela ``size`` (zoom de cobertura, foco no
    centro), sem bordas pretas: o enquadramento de um clipe novo para outro formato."""
    tracks = []
    for track in timeline.tracks:
        if track.kind is not TrackKind.VIDEO:
            tracks.append(track)
            continue
        clips = []
        for clip in track.clips:
            video = media[clip.media_id].info.video
            if clip.clip_id in clip_ids and video is not None:
                clip = replace(
                    clip,
                    zoom=AnimatedValue(cover_zoom(*video.display_size, *size)),
                    focus_x=CENTER_FOCUS,
                    focus_y=CENTER_FOCUS,
                )
            clips.append(clip)
        tracks.append(replace(track, clips=tuple(clips)))
    return Timeline(tuple(tracks))
