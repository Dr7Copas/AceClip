"""Timeline: trilhas e clipes (imutáveis; cada edição devolve uma nova ``Timeline``).

- Posições e durações em quadros do projeto; intervalos semiabertos ``[start, end)``,
  então clipes encostados são permitidos.
- ``source_in``: ponto exato (segundos, ``Fraction``) do arquivo de origem onde o clipe começa.
- Clipes com o mesmo ``link_id`` (ex.: vídeo e áudio de uma gravação) são editados juntos.
- Trilhas de vídeo: índice maior é desenhado por cima.
"""

import uuid
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field, replace
from enum import StrEnum
from fractions import Fraction
from itertools import pairwise
from math import ceil, floor

from app.domain.errors import DomainValidationError
from app.domain.frame_rate import FrameRate
from app.domain.media import MediaSource
from app.domain.timeline.adjustments import (
    CENTER_FOCUS,
    COLOR_RANGE,
    DEFAULT_VOLUME,
    FIT_ZOOM,
    FOCUS_RANGE,
    NEUTRAL_COLOR,
    VOLUME_RANGE,
    ZOOM_RANGE,
    AnimatedValue,
    Transition,
    validate_speed,
)
from app.domain.timeline.effects import ClipEffect, checked_effects
from app.domain.timeline.layout import Stack
from app.domain.timeline.speed import (
    Ramp,
    checked_ramp,
    screen_between,
    source_after,
    speed_map,
)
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
    speed: Fraction = field(default=Fraction(1), kw_only=True)
    ramp: Ramp = field(default=(), kw_only=True)  # se houver, vale no lugar de ``speed``
    volume: AnimatedValue = field(default=DEFAULT_VOLUME, kw_only=True)  # só áudio
    brightness: AnimatedValue = field(default=NEUTRAL_COLOR, kw_only=True)  # só vídeo
    contrast: AnimatedValue = field(default=NEUTRAL_COLOR, kw_only=True)
    saturation: AnimatedValue = field(default=NEUTRAL_COLOR, kw_only=True)
    zoom: AnimatedValue = field(default=FIT_ZOOM, kw_only=True)  # só vídeo
    focus_x: AnimatedValue = field(default=CENTER_FOCUS, kw_only=True)
    focus_y: AnimatedValue = field(default=CENTER_FOCUS, kw_only=True)
    fade_in: int = field(default=0, kw_only=True)  # quadros
    fade_out: int = field(default=0, kw_only=True)
    transition_out: Transition | None = field(default=None, kw_only=True)  # só vídeo
    effects: tuple[ClipEffect, ...] = field(default=(), kw_only=True)  # só vídeo, em ordem
    # dois recortes, um em cima do outro; zoom e foco valem sobre a tela já montada
    stack: Stack | None = field(default=None, kw_only=True)  # só vídeo
    # a própria imagem borrada no lugar das bordas pretas (sem efeito quando ela cobre a tela)
    blur_background: bool = field(default=False, kw_only=True)  # só vídeo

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
        object.__setattr__(self, "speed", validate_speed(self.speed))
        object.__setattr__(self, "ramp", checked_ramp(self.ramp))
        if self.ramp and self.speed != 1:
            raise TimelineError("Um clipe tem velocidade fixa ou rampa, não as duas")
        self._check_adjustments()

    def _check_adjustments(self) -> None:
        for field_name in ("fade_in", "fade_out"):
            value = getattr(self, field_name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise TimelineError(f"{field_name} inválido: {value!r}")
        if self.fade_in + self.fade_out > self.duration:
            raise TimelineError("Os fades não cabem no clipe")
        self.volume.require_range("Volume", VOLUME_RANGE)
        for name, value in (
            ("Brilho", self.brightness),
            ("Contraste", self.contrast),
            ("Saturação", self.saturation),
        ):
            value.require_range(name, COLOR_RANGE)
        self.zoom.require_range("Zoom", ZOOM_RANGE)
        self.focus_x.require_range("Foco horizontal", FOCUS_RANGE)
        self.focus_y.require_range("Foco vertical", FOCUS_RANGE)
        object.__setattr__(self, "effects", checked_effects(self.effects))
        colors = (self.brightness, self.contrast, self.saturation)
        if self.kind is TrackKind.VIDEO and self.volume != DEFAULT_VOLUME:
            raise TimelineError("Volume é ajuste de clipe de áudio")
        if self.kind is TrackKind.AUDIO and (
            any(color != NEUTRAL_COLOR for color in colors)
            or self.transition_out is not None
            or self.framed
            or self.effects
            or self.stack is not None
            or self.blur_background
        ):
            raise TimelineError(
                "Cor, enquadramento, transição e efeitos são ajustes de clipe de vídeo"
            )
        if self.transition_out is not None and not isinstance(self.transition_out, Transition):
            raise TimelineError("Transição inválida")
        if self.stack is not None and not isinstance(self.stack, Stack):
            raise TimelineError("Enquadramento empilhado inválido")
        if not isinstance(self.blur_background, bool):
            raise TimelineError("O fundo borrado é ligado ou desligado")

    @property
    def end(self) -> int:
        return self.start + self.duration

    @property
    def framed(self) -> bool:
        """Zoom ou foco diferentes do encaixe centralizado (o padrão)."""
        return (self.zoom, self.focus_x, self.focus_y) != (FIT_ZOOM, CENTER_FOCUS, CENTER_FOCUS)

    def source_seconds(self, frames: int, frame_rate: FrameRate) -> Fraction:
        """Quanto do arquivo os primeiros ``frames`` quadros do clipe percorrem."""
        return self._after(frames_to_seconds(frames, frame_rate)) - self.source_in

    def frame_at(self, seconds: Fraction, frame_rate: FrameRate) -> Fraction:
        """Posição exata (em quadros da timeline) onde ``seconds`` do arquivo aparece.
        Pode cair fora do clipe: quem chama confere."""
        elapsed = screen_between(self.source_in, seconds, self.speed, self.ramp)
        return self.start + elapsed * frame_rate.as_fraction()

    def source_at(self, frame: Fraction, frame_rate: FrameRate) -> Fraction:
        """Inverso de ``frame_at``: o segundo do arquivo mostrado no quadro ``frame``."""
        return self._after((frame - self.start) / frame_rate.as_fraction())

    def speed_at(self, frame: Fraction, frame_rate: FrameRate) -> Fraction:
        if not self.ramp:
            return self.speed
        return speed_map(self.ramp).speed_at(self.source_at(frame, frame_rate))

    def longest(self, media: MediaSource, frame_rate: FrameRate) -> int:
        """Quantos quadros completos cabem na mídia a partir do começo do clipe."""
        return max(0, floor(self.frame_at(media.info.duration, frame_rate)) - self.start)

    def _after(self, seconds: Fraction) -> Fraction:
        return source_after(self.source_in, seconds, self.speed, self.ramp)


@dataclass(frozen=True)
class Track:
    track_id: str
    kind: TrackKind
    clips: tuple[Clip, ...] = ()
    muted: bool = False  # só trilhas de áudio
    hidden: bool = False  # só trilhas de vídeo
    locked: bool = False  # impede editar os clipes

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
        for name in ("muted", "hidden", "locked"):
            if not isinstance(getattr(self, name), bool):
                raise TimelineError(f"{name} precisa ser verdadeiro ou falso")
        if (self.muted and self.kind is not TrackKind.AUDIO) or (
            self.hidden and self.kind is not TrackKind.VIDEO
        ):
            raise TimelineError("Silenciar é para áudio e ocultar é para vídeo")
        if clips != drop_invalid_transitions(clips):
            raise TimelineError("Transição em um corte que não a comporta")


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
        groups: dict[str, set[tuple]] = {}
        for clip in self.clips():
            if clip.link_id is not None:
                shape = (clip.media_id, clip.start, clip.duration, clip.source_in, clip.speed,
                         clip.ramp)  # fmt: skip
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


def max_duration_frames(
    media: MediaSource, source_in: Fraction, frame_rate: FrameRate, speed: Fraction = Fraction(1)
) -> int:
    """Quantos quadros completos cabem na mídia a partir de ``source_in``."""
    return max(0, floor((media.info.duration - source_in) / speed * frame_rate.as_fraction()))


def drop_invalid_transitions(clips: tuple[Clip, ...]) -> tuple[Clip, ...]:
    """Remove transições cujo corte não as comporta (clipes em ordem): precisa haver um
    clipe encostado depois, e as transições de entrada e saída precisam caber em cada um.

    A janela de um corte é ``[corte - before_right, corte + after_left)``: a de entrada ocupa
    os primeiros ``after_left`` quadros do clipe e a de saída os últimos ``before_right``."""
    result = []
    incoming = 0  # quadros que a transição anterior ocupa no início deste clipe
    for index, clip in enumerate(clips):
        transition = clip.transition_out
        if transition is not None:
            following = clips[index + 1] if index + 1 < len(clips) else None
            if (
                following is None
                or following.start != clip.end
                or incoming + transition.before_right > clip.duration
                or transition.after_left > following.duration
            ):
                clip = replace(clip, transition_out=None)
        incoming = clip.transition_out.after_left if clip.transition_out else 0
        result.append(clip)
    return tuple(result)


def validate_against_media(
    timeline: Timeline, media: Mapping[str, MediaSource], frame_rate: FrameRate
) -> None:
    for clip in timeline.clips():
        source = media.get(clip.media_id)
        if source is None:
            raise TimelineError("A timeline usa uma mídia que não está no projeto")
        _check_stream(clip, source)
        if clip.source_in + clip.source_seconds(clip.duration, frame_rate) > source.info.duration:
            raise TimelineError(f"O clipe passa do fim de {source.display_name}")
    for track in timeline.tracks:
        for left, right in pairwise(track.clips):
            _check_handles(left, right, media, frame_rate)


def _check_handles(
    left: Clip, right: Clip, media: Mapping[str, MediaSource], frame_rate: FrameRate
) -> None:
    transition = left.transition_out
    if transition is None:
        return
    limit = media[left.media_id].info.duration
    left_end = left.source_at(left.end + transition.after_left, frame_rate)
    problems = []
    excess = left_end - limit
    if excess > 0:
        missing = ceil(left.end + transition.after_left - left.frame_at(limit, frame_rate))
        problems.append(f"o fim do primeiro em {missing} quadro(s)")
    first = right.start - transition.before_right
    if right.source_at(first, frame_rate) < 0:
        missing = ceil(right.frame_at(Fraction(0), frame_rate) - first)
        problems.append(f"o começo do segundo em {missing} quadro(s)")
    if problems:
        # Os dois lados de uma vez: aparar um e só depois descobrir o outro frustra.
        again = "; depois encoste-os de novo" if excess > 0 else ""
        raise TimelineError(
            "A transição usa a gravação além do corte, e falta sobra: apare "
            + " e ".join(problems)
            + again
        )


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
