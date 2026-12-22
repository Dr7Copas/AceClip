"""Trechos da timeline que o player não mostra como a exportação (cor, zoom, fades, transições,
legendas, sobreposições, outra proporção), divididos em pedaços curtos para o preview tocando.

Cada pedaço vira um vídeo leve e sem som, feito pelo mesmo caminho da exportação. O plano de um
pedaço é medido a partir do começo dele: mudar o resto da timeline (ou empurrar o pedaço) não o
muda, então o arquivo já pronto continua valendo.
"""

from bisect import bisect_right
from dataclasses import dataclass, replace
from itertools import pairwise

from app.application.use_cases.render_plan import (
    caption_cues,
    fades_at,
    looks_different,
    overlay_cues,
    video_segments,
)
from app.domain.export.plan import RenderPlan, TransitionSegment, VideoSegment
from app.domain.frame_rate import FrameRate
from app.domain.project import AceClipProject, Resolution

CHUNK_SECONDS = 4
MERGE_SECONDS = 2.5  # um respiro menor que isso entre dois efeitos também é preparado
MAX_CHUNK_SEGMENTS = 10  # cada trecho é um arquivo aberto no FFmpeg (dois numa transição)
# Lado menor da imagem. Acima de 576 linhas de propósito: abaixo disso os players supõem as
# cores da TV antiga num vídeo que não informa o padrão, e a cor mudaria na troca.
SHORT_SIDE = 640


@dataclass(frozen=True)
class EffectChunk:
    start: int
    end: int
    segments: tuple[VideoSegment | TransitionSegment, ...]


def preview_size(resolution: Resolution) -> tuple[int, int]:
    shorter = min(resolution.width, resolution.height)
    if shorter <= SHORT_SIDE:
        return resolution.width, resolution.height
    return (
        round(resolution.width * SHORT_SIDE / shorter / 2) * 2,
        round(resolution.height * SHORT_SIDE / shorter / 2) * 2,
    )


def effect_chunks(project: AceClipProject) -> tuple[EffectChunk, ...]:
    if not project.timeline.has_clips:
        return ()
    segments = video_segments(project)
    fps = project.frame_rate.as_float()
    ranges = _merged(_effect_ranges(project, segments), round(MERGE_SECONDS * fps))
    longest = max(1, round(CHUNK_SECONDS * fps))
    starts = [start for start, _segment in segments]
    chunks: list[EffectChunk] = []
    for start, end in ranges:
        pieces = []
        for origin, segment in segments[max(0, bisect_right(starts, start) - 1) :]:
            if origin >= end:
                break
            pieces += _pieces(origin, segment, start, end, longest, project.frame_rate)
        chunks += _grouped(pieces, longest)
    return tuple(chunks)


def chunk_plan(project: AceClipProject, chunk: EffectChunk) -> RenderPlan:
    """O plano do pedaço, no tamanho do preview e sem som."""
    frames = chunk.end - chunk.start
    width, height = preview_size(project.resolution)
    captions = (c.shifted(chunk.start, frames) for c in caption_cues(project))
    overlays = (
        c.shifted(chunk.start, frames) for c in overlay_cues(project, project.timeline.duration)
    )
    return RenderPlan(
        project.frame_rate,
        width,
        height,
        frames,
        chunk.segments,
        (),
        captions=tuple(c for c in captions if c is not None),
        caption_style=project.caption_style,
        overlays=tuple(c for c in overlays if c is not None),
    )


def _effect_ranges(project: AceClipProject, segments) -> list[tuple[int, int]]:
    found = [(c.start, c.end) for c in caption_cues(project)]
    found += [(c.start, c.end) for c in overlay_cues(project, project.timeline.duration)]
    for start, segment in segments:
        end = start + segment.frames
        if isinstance(segment, TransitionSegment) or looks_different(segment, project.resolution):
            found.append((start, end))
        elif fades_at(segment, 0, segment.frames):
            clip_start = start - segment.offset
            fade_out = clip_start + segment.clip_frames - segment.fade_out
            found.append((start, min(end, clip_start + segment.fade_in)))
            found.append((max(start, fade_out), end))
    return sorted((a, b) for a, b in found if a < b)


def _merged(ranges: list[tuple[int, int]], gap: int) -> list[tuple[int, int]]:
    merged: list[tuple[int, int]] = []
    for start, end in ranges:
        if merged and start - merged[-1][1] <= gap:
            merged[-1] = (merged[-1][0], max(end, merged[-1][1]))
        else:
            merged.append((start, end))
    return merged


def _pieces(origin: int, segment, start: int, end: int, longest: int, rate: FrameRate):
    """O que do trecho cai em [start, end), em pedaços contados do começo do trecho. Uma
    transição entra sempre inteira."""
    if isinstance(segment, TransitionSegment):
        return [(origin, segment)]
    first, last = max(0, start - origin), min(segment.frames, end - origin)
    edges = [first, *range((first // longest + 1) * longest, last, longest), last]
    if len(edges) > 2 and edges[-1] - edges[-2] < longest // 4:
        del edges[-2]  # sem uma sobra minúscula no fim
    return [(origin + a, _part(segment, a, b - a, rate)) for a, b in pairwise(edges) if b > a]


def _part(segment: VideoSegment, skip: int, frames: int, rate: FrameRate) -> VideoSegment:
    if segment.media is None:
        return VideoSegment(frames)
    if skip == 0 and frames == segment.frames:
        return segment
    return replace(
        segment,
        frames=frames,
        offset=segment.offset + skip,
        source_start=segment.source_start + skip * rate.frame_duration * segment.speed,
    )


def _grouped(pieces, longest: int) -> list[EffectChunk]:
    chunks: list[EffectChunk] = []
    current: list = []
    start = length = 0
    for origin, piece in pieces:
        if current and (length + piece.frames > longest or len(current) >= MAX_CHUNK_SEGMENTS):
            chunks.append(EffectChunk(start, start + length, tuple(current)))
            current, length = [], 0
        if not current:
            start = origin
        current.append(piece)
        length += piece.frames
    if current:
        chunks.append(EffectChunk(start, start + length, tuple(current)))
    return chunks
