"""Preset: um conjunto de ajustes que o usuário aplica por escolha (Etapa 9.15).

Cada parte é opcional: ``None`` é "não mexe nisso". Uma lista vazia de efeitos é diferente: tira
os efeitos. Não há keyframes, que são instantes de um arquivo e não significam nada em outro."""

import uuid
from dataclasses import dataclass, replace
from enum import StrEnum
from pathlib import Path

from app.domain.captions import CaptionStyle
from app.domain.errors import DomainValidationError
from app.domain.frame_rate import FrameRate
from app.domain.motion import MotionSettings
from app.domain.timeline import ClipEffect, Direction, EffectKind, Transition, TransitionKind
from app.domain.timeline.adjustments import COLOR_RANGE
from app.domain.timeline.effects import checked_effects

NAME_LIMIT = 60
DESCRIPTION_LIMIT = 300
TRANSITION_MS = (20, 10_000)


class PresetError(Exception):
    """Operação com presets recusada (mensagem pronta para o usuário)."""


class PresetPart(StrEnum):
    EFFECTS = "effects"
    COLOR = "color"
    MOTION = "motion"
    TRANSITION = "transition"
    CAPTIONS = "caption_style"


@dataclass(frozen=True)
class ColorLook:
    brightness: int = 0
    contrast: int = 0
    saturation: int = 0

    def __post_init__(self) -> None:
        low, high = COLOR_RANGE
        for value in (self.brightness, self.contrast, self.saturation):
            if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
                raise DomainValidationError(f"Cor inválida: {value!r}")


@dataclass(frozen=True)
class TransitionLook:
    """A duração é em tempo: o mesmo preset serve a projetos de 30 e de 60 quadros."""

    kind: TransitionKind
    duration_ms: int
    direction: Direction = Direction.LEFT

    def __post_init__(self) -> None:
        low, high = TRANSITION_MS
        value = self.duration_ms
        if isinstance(value, bool) or not isinstance(value, int) or not low <= value <= high:
            raise DomainValidationError(f"Duração da transição inválida: {value!r}")
        Transition(self.kind, 1, self.direction)  # confere tipo e direção

    def at(self, rate: FrameRate) -> Transition:
        frames = max(1, round(self.duration_ms * rate.as_fraction() / 1000))
        return Transition(self.kind, frames, self.direction)

    @classmethod
    def of(cls, transition: Transition, rate: FrameRate) -> "TransitionLook":
        low, high = TRANSITION_MS
        length = round(transition.duration * 1000 / rate.as_fraction())
        return cls(transition.kind, min(high, max(low, length)), transition.direction)


@dataclass(frozen=True)
class Preset:
    preset_id: str
    name: str
    description: str = ""
    effects: tuple[ClipEffect, ...] | None = None
    color: ColorLook | None = None
    motion: MotionSettings | None = None  # nos cortes; num clipe só, no começo dele
    transition: TransitionLook | None = None
    caption_style: CaptionStyle | None = None  # vale para o projeto inteiro
    builtin: bool = False

    def __post_init__(self) -> None:
        name = self.name.strip() if isinstance(self.name, str) else ""
        if not name or len(name) > NAME_LIMIT or not name.isprintable():
            raise DomainValidationError(f"Dê ao preset um nome de até {NAME_LIMIT} letras.")
        object.__setattr__(self, "name", name)
        if not isinstance(self.description, str) or len(self.description) > DESCRIPTION_LIMIT:
            raise DomainValidationError("Descrição do preset inválida")
        for value, kind in (
            (self.color, ColorLook), (self.motion, MotionSettings),
            (self.transition, TransitionLook), (self.caption_style, CaptionStyle),
        ):  # fmt: skip
            if value is not None and not isinstance(value, kind):
                raise DomainValidationError(f"Parte do preset inválida: {value!r}")
        if self.effects is not None:
            object.__setattr__(self, "effects", checked_effects(self.effects))
            if any(effect.amount.animated for effect in self.effects):
                raise DomainValidationError("Um preset não guarda keyframes")
        if self.motion is not None and not (self.motion.zoom_percent or self.motion.shake):
            raise DomainValidationError("Escolha um zoom ou uma tremida para o movimento.")
        if not self.parts:
            raise DomainValidationError("Escolha pelo menos uma parte para o preset.")

    @property
    def parts(self) -> tuple[PresetPart, ...]:
        return tuple(part for part in PresetPart if getattr(self, part.value) is not None)

    @property
    def lut(self) -> Path | None:
        found = (e.file for e in self.effects or () if e.kind is EffectKind.LUT)
        return next(found, None)

    @property
    def font_file(self) -> Path | None:
        return None if self.caption_style is None else self.caption_style.font_path

    def files(self) -> tuple[tuple[PresetPart, Path], ...]:
        """Arquivos do usuário de que o preset depende. Um caminho sem pasta é um arquivo que
        não veio junto num preset importado (``located``)."""
        found = ((PresetPart.EFFECTS, self.lut), (PresetPart.CAPTIONS, self.font_file))
        return tuple((part, path) for part, path in found if path is not None)

    def located(self, part: PresetPart, path: Path) -> "Preset":
        """O mesmo preset com o arquivo da parte no lugar certo."""
        if part is PresetPart.EFFECTS:
            effects = tuple(
                replace(e, file=path) if e.kind is EffectKind.LUT else e for e in self.effects or ()
            )
            return replace(self, effects=effects)
        return replace(self, caption_style=replace(self.caption_style, font_path=path))


def new_preset_id() -> str:
    return uuid.uuid4().hex


def free_name(name: str, taken: set[str]) -> str:
    """O nome, ou ele com um número se já houver um igual."""
    used = {other.casefold() for other in taken}
    candidate, number = name, 2
    while candidate.casefold() in used:
        suffix = f" ({number})"
        candidate = name[: NAME_LIMIT - len(suffix)] + suffix
        number += 1
    return candidate
