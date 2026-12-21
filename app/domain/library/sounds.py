"""Efeitos sonoros gerados pelo AceClip: síntese determinística em Python puro (mesmos
bytes sempre), sem arquivos de terceiros nem licença. Amostras mono de -1 a 1."""

import math
import random
from collections.abc import Callable
from dataclasses import dataclass

SAMPLE_RATE = 48_000
PEAK = 0.8


def _normalized(samples: list[float]) -> list[float]:
    top = max((abs(v) for v in samples), default=0.0) or 1.0
    return [v * PEAK / top for v in samples]


def _sweep_noise(seconds: float, low: float, high: float, shape, seed: int) -> list[float]:
    """Ruído num passa-baixa de um polo cujo corte vai de ``low`` a ``high`` (Hz) segundo
    ``shape(t)`` (0–1), com o envelope ``shape``."""
    rnd = random.Random(seed)
    out, state = [], 0.0
    n = int(seconds * SAMPLE_RATE)
    for i in range(n):
        t = i / n
        level = shape(t)
        cutoff = low + (high - low) * level
        alpha = 1 - math.exp(-2 * math.pi * cutoff / SAMPLE_RATE)
        state += alpha * (rnd.uniform(-1, 1) - state)
        out.append(state * level)
    return out


def whoosh() -> list[float]:
    """Passagem rápida (~0,9 s): ruído que abre e fecha."""
    return _normalized(_sweep_noise(0.9, 300, 6000, lambda t: math.sin(math.pi * t) ** 2, 11))


def impact() -> list[float]:
    """Batida grave (~0,8 s): tom que despenca de 120 para 40 Hz e um estalo curto."""
    rnd = random.Random(23)
    out, phase = [], 0.0
    n = int(0.8 * SAMPLE_RATE)
    for i in range(n):
        t = i / SAMPLE_RATE
        phase += 2 * math.pi * (40 + 80 * math.exp(-t * 18)) / SAMPLE_RATE
        body = math.sin(phase) * math.exp(-t * 5)
        click = rnd.uniform(-1, 1) * math.exp(-t * 120) * 0.6
        out.append(body + click)
    return _normalized(out)


def riser() -> list[float]:
    """Subida (~2 s): ruído que abre e tom que sobe, crescendo até o fim."""
    noise = _sweep_noise(2.0, 200, 9000, lambda t: t**2, 37)
    out, phase = [], 0.0
    n = len(noise)
    for i, value in enumerate(noise):
        t = i / n
        phase += 2 * math.pi * (200 + 1000 * t**2) / SAMPLE_RATE
        tail = min(1.0, (n - i) / (0.02 * SAMPLE_RATE))  # fim sem estalo
        out.append((value + 0.35 * math.sin(phase) * t**2) * tail)
    return _normalized(out)


def snap() -> list[float]:
    """Estalo (~0,15 s): ruído agudo muito curto e um "ping" de 2 kHz."""
    rnd = random.Random(41)
    out, previous = [], 0.0
    n = int(0.15 * SAMPLE_RATE)
    for i in range(n):
        t = i / SAMPLE_RATE
        noise = rnd.uniform(-1, 1)
        high = noise - previous  # passa-alta simples
        previous = noise
        ping = math.sin(2 * math.pi * 2000 * t) * math.exp(-t * 60)
        out.append(high * math.exp(-t * 150) * 0.7 + ping * 0.5)
    return _normalized(out)


@dataclass(frozen=True)
class BuiltinSound:
    item_id: str  # também é o nome do arquivo gerado
    name: str
    synth: Callable[[], list[float]]


BUILTIN_SOUNDS: tuple[BuiltinSound, ...] = (
    BuiltinSound("aceclip-whoosh", "Whoosh (passagem)", whoosh),
    BuiltinSound("aceclip-impacto", "Impacto", impact),
    BuiltinSound("aceclip-subida", "Subida (riser)", riser),
    BuiltinSound("aceclip-estalo", "Estalo", snap),
)
