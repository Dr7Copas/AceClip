"""Timeline: trilhas e clipes (imutáveis; cada edição devolve uma nova ``Timeline``).

- Posições e durações em quadros do projeto; intervalos semiabertos ``[start, end)``,
  então clipes encostados são permitidos.
- ``source_in``: ponto exato (segundos, ``Fraction``) do arquivo de origem onde o clipe começa.
- Clipes com o mesmo ``link_id`` (ex.: vídeo e áudio de uma gravação) são editados juntos.
- Trilhas de vídeo: índice maior é desenhado por cima.
"""

import uuid
from collections.abc import Iterator, Mapping
from dataclasses import dataclass
from enum import StrEnum
from fractions import Fraction
from itertools import pairwise
from math import floor

from app.domain.errors import DomainValidationError
from app.domain.frame_rate import FrameRate
from app.domain.media import MediaSource
from app.domain.timing import exact_seconds, frames_to_seconds


class TimelineError(DomainValidationError):
    """Edição da timeline que violaria uma regra (mensagem pronta para o usuário)."""


class TrackKind(StrEnum):
    VIDEO = "video"
    AUDIO = "audio"


@dataclass(frozen=True)
class Clip:
    clip_id: str
    media_id: str
    kind: TrackKind
    stream_index: int  # faixa do arquivo que este clipe toca
    start: int
    duration: int
    source_in: Fraction = Fraction(0)
    link_id: str | None = None

    def __post_init__(self) -> None:
        for field_name in ("clip_id", "media_id"):
            object.__setattr__(self, field_name, _uuid(field_name, getattr(self, field_name)))
        if self.link_id is not None:
            object.__setattr__(self, "link_id", _uuid("link_id", self.link_id))
        if not isinstance(self.kind, TrackKind):
            raise TimelineError(f"Tipo de clipe inválido: {self.kind!r}")
        for field_name, minimum in (("stream_index", 0), ("start", 0), ("duration", 1)):
            value = getattr(self, field_name)
            if isinstance(value, bool) or not isinstance(value, int) or value < minimum:
                raise TimelineError(f"{field_name} inválido: {value!r}")
        object.__setattr__(self, "source_in", exact_seconds(self.source_in, "source_in"))

    @property
    def end(self) -> int:
        return self.start + self.duration


@dataclass(frozen=True)
class Track:
    track_id: str
    kind: TrackKind
    clips: tuple[Clip, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "track_id", _uuid("track_id", self.track_id))
        if not isinstance(self.kind, TrackKind):
            raise TimelineError(f"Tipo de trilha inválido: {self.kind!r}")
        clips = tuple(sorted(self.clips, key=lambda clip: clip.start))
        if any(clip.kind is not self.kind for clip in clips):
            raise TimelineError("Clipe de vídeo só vai em trilha de vídeo, e de áudio em áudio")
        for previous, current in pairwise(clips):
            if current.start < previous.end:
                raise TimelineError("Os clipes se sobrepõem na mesma trilha")
        object.__setattr__(self, "clips", clips)


@dataclass(frozen=True)
class Timeline:
    tracks: tuple[Track, ...] = ()

    def __post_init__(self) -> None:
        tracks = tuple(self.tracks)
        object.__setattr__(self, "tracks", tracks)
        track_ids = [track.track_id for track in tracks]
        clip_ids = [clip.clip_id for clip in self.clips()]
        if len(track_ids) != len(set(track_ids)) or len(clip_ids) != len(set(clip_ids)):
            raise TimelineError("Identificadores repetidos na timeline")
        groups: dict[str, set[tuple[str, int, int, Fraction]]] = {}
        for clip in self.clips():
            if clip.link_id is not None:
                shape = (clip.media_id, clip.start, clip.duration, clip.source_in)
                groups.setdefault(clip.link_id, set()).add(shape)
        if any(len(shapes) > 1 for shapes in groups.values()):
            raise TimelineError("Clipes vinculados precisam estar alinhados e usar a mesma mídia")

    def clips(self) -> Iterator[Clip]:
        for track in self.tracks:
            yield from track.clips

    @property
    def has_clips(self) -> bool:
        return any(track.clips for track in self.tracks)

    @property
    def duration(self) -> int:
        """Quadro onde termina o último clipe (0 se vazia)."""
        return max((clip.end for clip in self.clips()), default=0)

    def find(self, clip_id: str) -> tuple[Track, Clip]:
        for track in self.tracks:
            for clip in track.clips:
                if clip.clip_id == clip_id:
                    return track, clip
        raise TimelineError("Clipe não encontrado")

    def group(self, clip_id: str) -> tuple[Clip, ...]:
        """O clipe e os vinculados a ele."""
        _, clip = self.find(clip_id)
        if clip.link_id is None:
            return (clip,)
        return tuple(other for other in self.clips() if other.link_id == clip.link_id)


def max_duration_frames(media: MediaSource, source_in: Fraction, frame_rate: FrameRate) -> int:
    """Quantos quadros completos cabem na mídia a partir de ``source_in``."""
    return max(0, floor((media.info.duration - source_in) * frame_rate.as_fraction()))


def validate_against_media(
    timeline: Timeline, media: Mapping[str, MediaSource], frame_rate: FrameRate
) -> None:
    for clip in timeline.clips():
        source = media.get(clip.media_id)
        if source is None:
            raise TimelineError("A timeline usa uma mídia que não está no projeto")
        _check_stream(clip, source)
        if clip.source_in + frames_to_seconds(clip.duration, frame_rate) > source.info.duration:
            raise TimelineError(f"O clipe passa do fim de {source.display_name}")


def _check_stream(clip: Clip, source: MediaSource) -> None:
    if clip.kind is TrackKind.VIDEO:
        valid = source.info.video is not None and source.info.video.index == clip.stream_index
    else:
        valid = any(stream.index == clip.stream_index for stream in source.info.audio)
    if not valid:
        raise TimelineError(f"{source.display_name} não tem a faixa usada pelo clipe")


def new_id() -> str:
    return str(uuid.uuid4())


def _uuid(field_name: str, value: str) -> str:
    if not isinstance(value, str):
        raise TimelineError(f"{field_name} precisa ser texto")
    try:
        return str(uuid.UUID(value))
    except ValueError as error:
        raise TimelineError(f"{field_name} não é um UUID: {value!r}") from error
