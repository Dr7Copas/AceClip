"""Projeto do AceClip (entidade raiz do domínio).

Não conhece o formato de arquivo: ``format_name``/``format_version`` e a
serialização ficam na infraestrutura (Etapa 1.2). Mídia, trilhas e marcadores
entram na Fase 2, junto com a migração de formato correspondente.
"""

import unicodedata
import uuid
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime

from app.domain.errors import DomainValidationError
from app.domain.project.frame_rate import FrameRate
from app.domain.project.resolution import Resolution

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
        modified_at = self._next_modified_at(clock)
        self.frame_rate = frame_rate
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
        # Relógio do sistema pode voltar (NTP, fuso); nunca registrar modificação no passado.
        return max(now, self.modified_at)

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


def _require_aware(field_name: str, value: datetime) -> None:
    if not isinstance(value, datetime) or value.tzinfo is None or value.utcoffset() is None:
        raise DomainValidationError(f"{field_name} precisa ser data/hora com fuso horário")
