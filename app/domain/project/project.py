"""Projeto do AceClip (entidade raiz do domínio).

Não conhece o formato de arquivo: ``format_name``/``format_version`` e a
serialização ficam na infraestrutura (Etapa 1.2). Mídia, trilhas e marcadores
entram na Fase 2, junto com a migração de formato correspondente.
"""

import unicodedata
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta

from app.domain.captions import DEFAULT_CAPTION_STYLE, Caption, CaptionStyle, sorted_captions
from app.domain.errors import DomainValidationError
from app.domain.frame_rate import FrameRate
from app.domain.media import MediaSource
from app.domain.music import BeatCorrection, sorted_corrections
from app.domain.overlays import Overlay, checked_overlays
from app.domain.project.marker import Marker, sorted_markers
from app.domain.project.resolution import Resolution
from app.domain.project.state import ProjectState
from app.domain.timeline import Timeline, validate_against_media

DEFAULT_PROJECT_NAME = "Novo Projeto"
MAX_NAME_LENGTH = 200

Clock = Callable[[], datetime]


def utc_now() -> datetime:
    return datetime.now(UTC)


def new_project_id() -> str:
    return str(uuid.uuid4())


@dataclass(eq=False)
class AceClipProject:
    """Use ``AceClipProject.create`` para projetos novos; o construtor serve para
    reconstruir projetos existentes (ex.: ao abrir um arquivo)."""

    project_id: str
    name: str
    created_at: datetime
    modified_at: datetime
    frame_rate: FrameRate = field(default=FrameRate.FPS_30)
    resolution: Resolution = field(default=Resolution.FULL_HD)
    media: tuple[MediaSource, ...] = ()
    timeline: Timeline = field(default_factory=Timeline)
    markers: tuple[Marker, ...] = ()
    captions: tuple[Caption, ...] = ()
    beat_corrections: tuple[BeatCorrection, ...] = ()
    caption_style: CaptionStyle = DEFAULT_CAPTION_STYLE
    overlays: tuple[Overlay, ...] = ()

    def __post_init__(self) -> None:
        self.project_id = validate_project_id(self.project_id)
        self.name = validate_project_name(self.name)
        _require_aware("created_at", self.created_at)
        _require_aware("modified_at", self.modified_at)
        if self.modified_at < self.created_at:
            raise DomainValidationError("modified_at não pode ser anterior a created_at")
        if not isinstance(self.frame_rate, FrameRate):
            raise DomainValidationError("frame_rate precisa ser FrameRate")
        if not isinstance(self.resolution, Resolution):
            raise DomainValidationError("resolution precisa ser Resolution")
        self.media = tuple(self.media)
        if len({source.media_id for source in self.media}) != len(self.media):
            raise DomainValidationError("Mídias repetidas no projeto")
        validate_against_media(self.timeline, self.media_by_id, self.frame_rate)
        self.markers = sorted_markers(tuple(self.markers))
        self.captions = _checked_captions(tuple(self.captions), self.media_by_id)
        self.beat_corrections = _checked_corrections(tuple(self.beat_corrections), self.media_by_id)
        if not isinstance(self.caption_style, CaptionStyle):
            raise DomainValidationError("caption_style precisa ser CaptionStyle")
        self.overlays = checked_overlays(tuple(self.overlays))

    @classmethod
    def create(
        cls,
        name: str = DEFAULT_PROJECT_NAME,
        frame_rate: FrameRate = FrameRate.FPS_30,
        resolution: Resolution = Resolution.FULL_HD,
        *,
        clock: Clock = utc_now,
        id_factory: Callable[[], str] = new_project_id,
    ) -> "AceClipProject":
        now = clock()
        return cls(
            project_id=id_factory(),
            name=name,
            created_at=now,
            modified_at=now,
            frame_rate=frame_rate,
            resolution=resolution,
        )

    def rename(self, name: str, *, clock: Clock = utc_now) -> None:
        validated = validate_project_name(name)
        modified_at = self._next_modified_at(clock)
        self.name = validated
        self.modified_at = modified_at

    def change_frame_rate(self, frame_rate: FrameRate, *, clock: Clock = utc_now) -> None:
        if not isinstance(frame_rate, FrameRate):
            raise DomainValidationError("frame_rate precisa ser FrameRate")
        if frame_rate != self.frame_rate and (
            self.timeline.has_clips or self.markers or self.overlays
        ):
            raise DomainValidationError(
                "A taxa de quadros não pode mudar depois que há clipes, marcadores ou "
                "sobreposições."
            )
        modified_at = self._next_modified_at(clock)
        self.frame_rate = frame_rate
        self.modified_at = modified_at

    @property
    def media_by_id(self) -> dict[str, MediaSource]:
        return {source.media_id: source for source in self.media}

    def add_marker(self, marker: Marker, *, clock: Clock = utc_now) -> None:
        markers = sorted_markers((*self.markers, marker))
        modified_at = self._next_modified_at(clock)
        self.markers = markers
        self.modified_at = modified_at

    def remove_marker(self, marker_id: str, *, clock: Clock = utc_now) -> None:
        markers = tuple(m for m in self.markers if m.marker_id != marker_id)
        if len(markers) == len(self.markers):
            raise DomainValidationError("Marcador não encontrado")
        modified_at = self._next_modified_at(clock)
        self.markers = markers
        self.modified_at = modified_at

    def state(self) -> ProjectState:
        return ProjectState(
            self.name,
            self.frame_rate,
            self.resolution,
            self.media,
            self.timeline,
            self.markers,
            self.captions,
            self.beat_corrections,
            self.caption_style,
            self.overlays,
        )

    def restore(self, state: ProjectState, *, clock: Clock = utc_now) -> None:
        """Volta o conteúdo a um estado anterior (desfazer/refazer), validando tudo antes."""
        name = validate_project_name(state.name)
        media = tuple(state.media)
        validate_against_media(
            state.timeline, {source.media_id: source for source in media}, state.frame_rate
        )
        markers = sorted_markers(tuple(state.markers))
        captions = _checked_captions(
            tuple(state.captions), {source.media_id: source for source in media}
        )
        corrections = _checked_corrections(
            tuple(state.beat_corrections), {source.media_id: source for source in media}
        )
        if not isinstance(state.caption_style, CaptionStyle):
            raise DomainValidationError("caption_style precisa ser CaptionStyle")
        overlays = checked_overlays(tuple(state.overlays))
        modified_at = self._next_modified_at(clock)
        self.overlays = overlays
        self.markers = markers
        self.captions = captions
        self.caption_style = state.caption_style
        self.beat_corrections = corrections
        self.name = name
        self.frame_rate = state.frame_rate
        self.resolution = state.resolution
        self.media = media
        self.timeline = state.timeline
        self.modified_at = modified_at

    def add_media(self, source: MediaSource, *, clock: Clock = utc_now) -> None:
        if source.media_id in self.media_by_id:
            raise DomainValidationError("Essa mídia já está no projeto")
        modified_at = self._next_modified_at(clock)
        self.media = (*self.media, source)
        self.modified_at = modified_at

    def remove_media(self, media_id: str, *, clock: Clock = utc_now) -> None:
        if media_id not in self.media_by_id:
            raise DomainValidationError("Mídia não encontrada no projeto")
        if any(clip.media_id == media_id for clip in self.timeline.clips()):
            raise DomainValidationError(
                "A mídia está em uso na timeline; apague os clipes antes de removê-la."
            )
        modified_at = self._next_modified_at(clock)
        self.media = tuple(s for s in self.media if s.media_id != media_id)
        self.captions = tuple(c for c in self.captions if c.media_id != media_id)  # junto
        self.beat_corrections = tuple(c for c in self.beat_corrections if c.media_id != media_id)
        self.modified_at = modified_at

    def set_timeline(self, timeline: Timeline, *, clock: Clock = utc_now) -> None:
        """Única porta para alterar a timeline: valida contra a mídia e marca a alteração."""
        if timeline == self.timeline:
            return
        validate_against_media(timeline, self.media_by_id, self.frame_rate)
        modified_at = self._next_modified_at(clock)
        self.timeline = timeline
        self.modified_at = modified_at

    def replace_captions(
        self, media_ids: set[str], captions: tuple[Caption, ...], *, clock: Clock = utc_now
    ) -> None:
        """Troca as legendas dessas mídias pelas novas (ex.: gerar de novo da fala)."""
        if any(c.media_id not in media_ids for c in captions):
            raise DomainValidationError("Legenda de uma mídia fora da troca")
        kept = tuple(c for c in self.captions if c.media_id not in media_ids)
        self._set_captions((*kept, *captions), clock)

    def update_caption(self, caption: Caption, *, clock: Clock = utc_now) -> None:
        """Substitui a legenda de mesmo id (texto ou tempos editados)."""
        if all(c.caption_id != caption.caption_id for c in self.captions):
            raise DomainValidationError("Legenda não encontrada")
        others = tuple(c for c in self.captions if c.caption_id != caption.caption_id)
        self._set_captions((*others, caption), clock)

    def remove_caption(self, caption_id: str, *, clock: Clock = utc_now) -> None:
        captions = tuple(c for c in self.captions if c.caption_id != caption_id)
        if len(captions) == len(self.captions):
            raise DomainValidationError("Legenda não encontrada")
        self._set_captions(captions, clock)

    def remove_captions(self, caption_ids: set[str], *, clock: Clock = utc_now) -> None:
        if not caption_ids <= {c.caption_id for c in self.captions}:
            raise DomainValidationError("Legenda não encontrada")
        kept = tuple(c for c in self.captions if c.caption_id not in caption_ids)
        self._set_captions(kept, clock)

    def _set_captions(self, captions: tuple[Caption, ...], clock: Clock) -> None:
        checked = _checked_captions(captions, self.media_by_id)
        if checked == self.captions:
            return
        modified_at = self._next_modified_at(clock)
        self.captions = checked
        self.modified_at = modified_at

    def beat_correction(self, media_id: str) -> BeatCorrection | None:
        return next((c for c in self.beat_corrections if c.media_id == media_id), None)

    def set_beat_correction(self, correction: BeatCorrection, *, clock: Clock = utc_now) -> None:
        """Troca a correção das batidas dessa mídia; uma correção neutra apaga a anterior."""
        others = tuple(c for c in self.beat_corrections if c.media_id != correction.media_id)
        checked = _checked_corrections((*others, correction), self.media_by_id)
        if checked == self.beat_corrections:
            return
        modified_at = self._next_modified_at(clock)
        self.beat_corrections = checked
        self.modified_at = modified_at

    def set_caption_style(self, style: CaptionStyle, *, clock: Clock = utc_now) -> None:
        if not isinstance(style, CaptionStyle):
            raise DomainValidationError("caption_style precisa ser CaptionStyle")
        if style == self.caption_style:
            return
        modified_at = self._next_modified_at(clock)
        self.caption_style = style
        self.modified_at = modified_at

    def set_overlays(self, overlays: tuple[Overlay, ...], *, clock: Clock = utc_now) -> None:
        """Troca a lista inteira (a ordem é a de empilhamento)."""
        checked = checked_overlays(tuple(overlays))
        if checked == self.overlays:
            return
        modified_at = self._next_modified_at(clock)
        self.overlays = checked
        self.modified_at = modified_at

    def change_resolution(self, resolution: Resolution, *, clock: Clock = utc_now) -> None:
        if not isinstance(resolution, Resolution):
            raise DomainValidationError("resolution precisa ser Resolution")
        modified_at = self._next_modified_at(clock)
        self.resolution = resolution
        self.modified_at = modified_at

    def _next_modified_at(self, clock: Clock) -> datetime:
        # Valida antes de qualquer alteração: um erro não deixa o projeto pela metade.
        now = clock()
        _require_aware("modified_at", now)
        # Sempre estritamente depois: o relógio pode voltar (NTP, fuso) ou repetir o mesmo
        # valor (resolução de ~16 ms no Windows), e a alteração precisa continuar visível.
        return now if now > self.modified_at else self.modified_at + timedelta(microseconds=1)

    def __eq__(self, other: object) -> bool:
        # Identidade de entidade: mesmo projeto = mesmo ID.
        return isinstance(other, AceClipProject) and other.project_id == self.project_id

    def __hash__(self) -> int:
        return hash(self.project_id)


def validate_project_id(value: str) -> str:
    if not isinstance(value, str):
        raise DomainValidationError("project_id precisa ser texto")
    try:
        parsed = uuid.UUID(value)
    except ValueError as error:
        raise DomainValidationError(f"project_id não é um UUID: {value!r}") from error
    return str(parsed)


def validate_project_name(value: str) -> str:
    if not isinstance(value, str):
        raise DomainValidationError("Nome do projeto precisa ser texto")
    name = unicodedata.normalize("NFC", value).strip()
    if not name:
        raise DomainValidationError("Nome do projeto não pode ficar vazio")
    if len(name) > MAX_NAME_LENGTH:
        raise DomainValidationError(f"Nome do projeto passa de {MAX_NAME_LENGTH} caracteres")
    if any(unicodedata.category(char) == "Cc" for char in name):
        raise DomainValidationError("Nome do projeto contém caracteres de controle")
    return name


def _checked_captions(
    captions: tuple[Caption, ...], media: dict[str, MediaSource]
) -> tuple[Caption, ...]:
    if any(not isinstance(c, Caption) for c in captions):
        raise DomainValidationError("Legendas inválidas")
    if any(c.media_id not in media for c in captions):
        raise DomainValidationError("Legenda de uma mídia que não está no projeto")
    return sorted_captions(captions)


def _checked_corrections(
    corrections: tuple[BeatCorrection, ...], media: dict[str, MediaSource]
) -> tuple[BeatCorrection, ...]:
    checked = sorted_corrections(corrections)
    if any(c.media_id not in media for c in checked):
        raise DomainValidationError("Correção de batidas de uma mídia que não está no projeto")
    return checked


def _require_aware(field_name: str, value: datetime) -> None:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise DomainValidationError(f"{field_name} precisa ser data/hora com fuso horário")
