"""Batidas das músicas na timeline: do tempo do arquivo (com a correção do usuário) para
quadros, clipe a clipe (corte, posição e velocidade de cada um).

As batidas não são guardadas na timeline: são calculadas da música, então acompanham o clipe."""

import math
from collections.abc import Collection, Mapping
from dataclasses import dataclass
from fractions import Fraction

from app.application.use_cases.silence_cut import audio_track_options
from app.domain.errors import DomainValidationError
from app.domain.frame_rate import FrameRate
from app.domain.music import BeatCorrection, MusicMap, corrected_beats
from app.domain.project import AceClipProject
from app.domain.timeline import Clip, TrackKind

EVERY = (1, 2, 4, 8)


@dataclass(frozen=True)
class SongOption:
    media_id: str
    stream_index: int
    name: str


@dataclass(frozen=True)
class SongBeats:
    """Uma música lida e quais batidas dela usar: uma a cada ``every``, da ``first`` em diante
    (o começo do compasso não é detectado: quem ouve escolhe)."""

    stream_index: int
    music: MusicMap
    every: int = 1
    first: int = 1

    def __post_init__(self) -> None:
        if self.every not in EVERY or not 1 <= self.first <= self.every:
            raise DomainValidationError("Escolha de batidas inválida")


def song_options(project: AceClipProject) -> list[SongOption]:
    """Os sons da timeline: os soltos primeiro (música), depois os de gravações; em cada
    grupo, o que ocupa mais tempo primeiro."""
    recorded = {o.track_id for o in audio_track_options(project.timeline) if o.from_recording}
    length: dict[tuple[bool, str, int], int] = {}
    for track in project.timeline.tracks:
        if track.kind is TrackKind.AUDIO:
            for clip in track.clips:
                key = (track.track_id in recorded, clip.media_id, clip.stream_index)
                length[key] = length.get(key, 0) + clip.duration
    options = {}
    for _recorded, media_id, stream_index in sorted(length, key=lambda k: (k[0], -length[k])):
        source = project.media_by_id[media_id]
        title = next((s.title for s in source.info.audio if s.index == stream_index), "")
        name = " · ".join(part for part in (source.display_name, title) if part)
        options.setdefault((media_id, stream_index), SongOption(media_id, stream_index, name))
    return list(options.values())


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


def clip_beats(
    project: AceClipProject,
    songs: Mapping[str, SongBeats],
    trying: BeatCorrection | None = None,
) -> dict[str, tuple[int, ...]]:
    """``clip_id`` -> quadros das batidas escolhidas, para os clipes das músicas de ``songs``
    (por mídia). ``trying``: correção ainda não aplicada ao projeto."""
    chosen: dict[str, tuple[int, ...]] = {}
    result: dict[str, tuple[int, ...]] = {}
    for clip in project.timeline.clips():
        media_id = clip.media_id
        song = songs.get(media_id)
        if clip.kind is not TrackKind.AUDIO or song is None:
            continue
        if clip.stream_index != song.stream_index:
            continue
        if media_id not in chosen:
            use_trying = trying is not None and trying.media_id == media_id
            chosen[media_id] = corrected_beats(
                trying if use_trying else project.beat_correction(media_id),
                song.music,
                math.floor(project.media_by_id[media_id].info.duration * 1000),
                song.every,
                song.first,
            )
        frames = beats_in_clip(chosen[media_id], clip, project.frame_rate)
        if frames:
            result[clip.clip_id] = frames
    return result


def all_beats(by_clip: Mapping[str, Collection[int]]) -> tuple[int, ...]:
    """Os quadros de todas as músicas juntas, em ordem."""
    return tuple(sorted({frame for frames in by_clip.values() for frame in frames}))
