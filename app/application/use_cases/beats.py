"""Batidas das músicas na timeline: do tempo do arquivo (com a correção do usuário) para
quadros, clipe a clipe (corte, posição e velocidade de cada um).

Só ajuda a editar (desenho e encaixe): nada disso entra na exportação."""

import math
from collections.abc import Mapping
from fractions import Fraction

from app.domain.frame_rate import FrameRate
from app.domain.music import MusicMap, corrected_beats
from app.domain.project import AceClipProject
from app.domain.timeline import Clip, TrackKind


def beats_in_clip(beats_ms: tuple[int, ...], clip: Clip, frame_rate: FrameRate) -> tuple[int, ...]:
    """Quadros da timeline das batidas que caem no trecho usado do clipe (arredonda para o
    quadro mais próximo)."""
    per_frame = frame_rate.frame_duration * clip.speed  # segundos do arquivo por quadro
    source_end = clip.source_in + clip.duration * per_frame
    frames = []
    for beat in beats_ms:
        moment = Fraction(beat, 1000)
        if not clip.source_in <= moment < source_end:
            continue
        frame = clip.start + math.floor((moment - clip.source_in) / per_frame + Fraction(1, 2))
        if frame < clip.end:
            frames.append(frame)
    return tuple(frames)


def clip_beats(project: AceClipProject, maps: Mapping[str, MusicMap]) -> dict[str, tuple[int, ...]]:
    """clip_id -> quadros das batidas, para os clipes de áudio de mídias com batidas (mapa
    analisado ou andamento fixo)."""
    by_media: dict[str, tuple[int, ...]] = {}
    result: dict[str, tuple[int, ...]] = {}
    for track in project.timeline.tracks:
        if track.kind is not TrackKind.AUDIO:
            continue
        for clip in track.clips:
            media_id = clip.media_id
            if media_id not in by_media:
                source = project.media_by_id[media_id]
                by_media[media_id] = corrected_beats(
                    project.beat_correction(media_id),
                    maps.get(media_id),
                    math.floor(source.info.duration * 1000),
                )
            frames = beats_in_clip(by_media[media_id], clip, project.frame_rate)
            if frames:
                result[clip.clip_id] = frames
    return result
