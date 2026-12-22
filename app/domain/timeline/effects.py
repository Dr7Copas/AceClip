"""Efeitos de imagem de um clipe de vídeo (formato v10), aplicados na ordem da lista e no
máximo um de cada tipo.

A força é animável como os outros ajustes: um efeito só num pedaço do clipe é um keyframe
de 0 antes e outro depois. O movimento não usa sorteio: o mesmo efeito sai sempre igual."""

from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from app.domain.errors import DomainValidationError
from app.domain.timeline.adjustments import AnimatedValue

AMOUNT_RANGE = (0, 100)
EFFECT_SPEED_RANGE = (10, 400)  # %
DEFAULT_AMOUNT = AnimatedValue(50)
LUT_EXTENSION = ".cube"


class EffectKind(StrEnum):
    SHAKE = "shake"
    GLITCH = "glitch"
    VHS = "vhs"
    BLUR = "blur"
    VIGNETTE = "vignette"
    LUT = "lut"  # tabela de cores de um arquivo .cube do usuário


@dataclass(frozen=True)
class ClipEffect:
    kind: EffectKind
    amount: AnimatedValue = DEFAULT_AMOUNT
    speed: int = 100  # % do ritmo normal (só importa nos que se mexem)
    file: Path | None = None  # só LUT; precisa existir ao exportar

    @property
    def visible(self) -> bool:
        """Muda a imagem em algum momento (força sempre 0 é como não ter o efeito)."""
        keys = self.amount.keyframes
        return any(key.value for key in keys) if keys else self.amount.base > 0

    def __post_init__(self) -> None:
        if not isinstance(self.kind, EffectKind):
            raise DomainValidationError(f"Efeito inválido: {self.kind!r}")
        if not isinstance(self.amount, AnimatedValue):
            raise DomainValidationError("Força do efeito inválida")
        self.amount.require_range("Força do efeito", AMOUNT_RANGE)
        low, high = EFFECT_SPEED_RANGE
        if (
            isinstance(self.speed, bool)
            or not isinstance(self.speed, int)
            or not low <= self.speed <= high
        ):
            raise DomainValidationError(f"Velocidade do efeito inválida: {self.speed!r}")
        if self.kind is not EffectKind.LUT:
            if self.file is not None:
                raise DomainValidationError("Só o efeito de tabela de cores usa um arquivo")
        elif not isinstance(self.file, Path) or self.file.suffix.lower() != LUT_EXTENSION:
            raise DomainValidationError("Tabela de cores: use um arquivo .cube")


def checked_effects(effects: tuple[ClipEffect, ...]) -> tuple[ClipEffect, ...]:
    effects = tuple(effects)
    if not all(isinstance(effect, ClipEffect) for effect in effects):
        raise DomainValidationError("Efeito inválido")
    if len({effect.kind for effect in effects}) != len(effects):
        raise DomainValidationError("Só um efeito de cada tipo por clipe")
    return effects
