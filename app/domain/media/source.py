"""Mídia de origem referenciada por um projeto (os arquivos nunca são alterados).

Só descreve o arquivo; quem lê os metadados é a infraestrutura (ffprobe).
"""

import uuid
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path

from app.domain.errors import DomainValidationError
from app.domain.frame_rate import FrameRate
from app.domain.timing import exact_seconds

ROTATIONS = (0, 90, 180, 270)
# Uma foto não tem fim. Ela ganha uma duração combinada, e o clipe começa no meio dela: sobra
# para os dois lados, tanto para esticar as bordas quanto para as transições.
PHOTO_DURATION = Fraction(3600)
PHOTO_START = PHOTO_DURATION / 2


@dataclass(frozen=True)
class VideoStreamInfo:
    """``width``/``height`` são os valores gravados, antes da rotação de exibição.

    ``rotation`` segue o ffprobe: graus **anti-horários** a aplicar na exibição.
    """

    index: int
    codec_name: str
    width: int
    height: int
    frame_rate: FrameRate | None = None  # média; None se o arquivo não informar
    variable_frame_rate: bool = False
    rotation: int = 0  # graus, 0/90/180/270
    still: bool = False  # foto (formato v10): um quadro só; ``duration`` é a combinada

    def __post_init__(self) -> None:
        _require_index(self.index)
        _require_text("codec_name", self.codec_name)
        _require_positive("width", self.width)
        _require_positive("height", self.height)
        if self.frame_rate is not None and not isinstance(self.frame_rate, FrameRate):
            raise DomainValidationError("frame_rate precisa ser FrameRate ou None")
        if isinstance(self.rotation, bool) or not isinstance(self.rotation, int):
            raise DomainValidationError(f"rotation precisa ser inteiro: {self.rotation!r}")
        if not isinstance(self.still, bool):
            raise DomainValidationError("still precisa ser verdadeiro ou falso")
        normalized = self.rotation % 360
        if normalized not in ROTATIONS:
            raise DomainValidationError(f"rotation precisa ser múltiplo de 90: {self.rotation}")
        object.__setattr__(self, "rotation", normalized)

    @property
    def display_size(self) -> tuple[int, int]:
        """Largura e altura como o vídeo aparece na tela."""
        if self.rotation in (90, 270):
            return self.height, self.width
        return self.width, self.height


@dataclass(frozen=True)
class AudioStreamInfo:
    index: int
    codec_name: str
    sample_rate: int
    channels: int
    title: str = ""  # nome da faixa, se o arquivo informar (ex.: microfone)

    def __post_init__(self) -> None:
        _require_index(self.index)
        _require_text("codec_name", self.codec_name)
        _require_positive("sample_rate", self.sample_rate)
        _require_positive("channels", self.channels)
        if not isinstance(self.title, str):
            raise DomainValidationError("title precisa ser texto")


@dataclass(frozen=True)
class MediaInfo:
    """Gravações podem ter zero, uma ou várias faixas de áudio (ex.: jogo e microfone)."""

    duration: Fraction
    video: VideoStreamInfo | None = None
    audio: tuple[AudioStreamInfo, ...] = ()

    def __post_init__(self) -> None:
        duration = exact_seconds(self.duration, "duration")
        if duration == 0:
            raise DomainValidationError("Mídia com duração zero")
        object.__setattr__(self, "duration", duration)
        object.__setattr__(self, "audio", tuple(self.audio))
        if self.video is None and not self.audio:
            raise DomainValidationError("Mídia precisa ter vídeo ou áudio")
        indexes = [stream.index for stream in self.audio]
        if self.video is not None:
            indexes.append(self.video.index)
        if len(indexes) != len(set(indexes)):
            raise DomainValidationError("Faixas com índice repetido")

    @property
    def is_photo(self) -> bool:
        return self.video is not None and self.video.still

    @property
    def has_video(self) -> bool:
        return self.video is not None

    @property
    def has_audio(self) -> bool:
        return bool(self.audio)


@dataclass(frozen=True)
class MediaFingerprint:
    """Identificação barata para perceber arquivo trocado (não é hash do conteúdo)."""

    size_bytes: int
    modified_ns: int

    def __post_init__(self) -> None:
        for field_name in ("size_bytes", "modified_ns"):
            value = getattr(self, field_name)
            if isinstance(value, bool) or not isinstance(value, int) or value < 0:
                raise DomainValidationError(f"{field_name} inválido: {value!r}")


@dataclass(frozen=True, eq=False)
class MediaSource:
    """Arquivo de mídia usado pelo projeto; clipes se referem a ele por ``media_id``."""

    media_id: str
    path: Path
    fingerprint: MediaFingerprint
    info: MediaInfo

    def __post_init__(self) -> None:
        object.__setattr__(self, "media_id", _validate_media_id(self.media_id))
        if not isinstance(self.path, Path) or not self.path.is_absolute():
            raise DomainValidationError(f"Caminho da mídia precisa ser absoluto: {self.path}")
        if not isinstance(self.fingerprint, MediaFingerprint):
            raise DomainValidationError("fingerprint precisa ser MediaFingerprint")
        if not isinstance(self.info, MediaInfo):
            raise DomainValidationError("info precisa ser MediaInfo")

    @property
    def display_name(self) -> str:
        return self.path.name

    def __eq__(self, other: object) -> bool:
        return isinstance(other, MediaSource) and other.media_id == self.media_id

    def __hash__(self) -> int:
        return hash(self.media_id)


def new_media_id() -> str:
    return str(uuid.uuid4())


def _validate_media_id(value: str) -> str:
    if not isinstance(value, str):
        raise DomainValidationError("media_id precisa ser texto")
    try:
        return str(uuid.UUID(value))
    except ValueError as error:
        raise DomainValidationError(f"media_id não é um UUID: {value!r}") from error


def _require_index(value: int) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise DomainValidationError(f"Índice de faixa inválido: {value!r}")


def _require_positive(field_name: str, value: int) -> None:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise DomainValidationError(f"{field_name} precisa ser inteiro positivo: {value!r}")


def _require_text(field_name: str, value: str) -> None:
    if not isinstance(value, str) or not value.strip():
        raise DomainValidationError(f"{field_name} não pode ficar vazio")
