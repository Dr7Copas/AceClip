"""Movimento das legendas: como ela está num quadro, contado do início inteiro dela.

Só contas: quem desenha recebe uma ``CaptionPose``. As durações são em segundos, então o
movimento é o mesmo em qualquer taxa de quadros; nada é sorteado, para o preview, o quadro
pausado e a exportação saírem iguais."""

import math
from collections.abc import Sequence
from dataclasses import dataclass

from app.domain.captions.style import CaptionAnimation, CaptionStyle

ENTRANCE_SECONDS = {CaptionAnimation.ZOOM: 0.3, CaptionAnimation.BOUNCE: 0.55}
BEAT_SECONDS = 0.25
WORD_FADE_SECONDS = 0.12
LETTERS_PER_SECOND = 22
TYPED_BY = 0.8  # a digitação termina, no máximo, neste ponto da legenda
SHAKES_PER_SECOND = 15
BEAT_GROWTH = 0.24  # com a intensidade no máximo
BEAT_SIDE_MARGIN = 0.10  # da largura: deixa espaço para a legenda crescer sem ser cortada


@dataclass(frozen=True)
class CaptionPose:
    scale: float = 1.0
    x: float = 0.0  # em alturas de letra; positivo vai para a direita
    y: float = 0.0  # positivo desce
    letters: int | None = None  # letras à mostra; None = todas
    words: tuple[float, ...] | None = None  # opacidade de cada palavra; None = todas à mostra


REST = CaptionPose()


def caption_pose(
    style: CaptionStyle,
    frame: int,
    length: int,
    fps: float,
    word_starts: Sequence[int],
    letters: int,
) -> CaptionPose:
    """``frame`` e ``word_starts`` contam do início da legenda, que dura ``length`` quadros."""
    kind = style.animation
    speed, force = style.animation_speed / 100, style.animation_intensity / 100
    if kind in ENTRANCE_SECONDS:
        frames = max(1, min(round(ENTRANCE_SECONDS[kind] / speed * fps), length // 2))
        done = (frame + 1) / frames
        if done >= 1:
            return REST
        if kind is CaptionAnimation.ZOOM:
            return CaptionPose(scale=round(1 - 0.7 * force * (1 - done) ** 3, 3))
        return CaptionPose(y=round(2 * force * (1 - done) ** 2 * math.cos(2.5 * math.pi * done), 3))
    if kind is CaptionAnimation.BEAT:
        start = max((s for s in word_starts if s <= frame), default=None)
        past = 1.0 if start is None else (frame - start) / (BEAT_SECONDS / speed * fps)
        if past >= 1:
            return REST
        return CaptionPose(scale=round(1 + BEAT_GROWTH * force * (1 - past) ** 2, 3))
    if kind is CaptionAnimation.SHAKE:
        step = int(frame / fps * SHAKES_PER_SECOND * speed)
        reach = 0.16 * force
        return CaptionPose(
            x=round(reach * _wobble(2 * step), 3), y=round(reach * _wobble(2 * step + 1), 3)
        )
    if kind is CaptionAnimation.TYPEWRITER:
        rate = max(LETTERS_PER_SECOND * speed, letters / (TYPED_BY * length / fps))
        shown = int(frame / fps * rate) + 1
        return REST if shown >= letters else CaptionPose(letters=shown)
    if kind is CaptionAnimation.WORD_BY_WORD:
        frames = max(1.0, WORD_FADE_SECONDS / speed * fps)
        seen = tuple(
            # a primeira aparece com a legenda, mesmo se a fala começar um pouco depois
            round(min(1.0, max(0.0, (frame - (start if n else 0) + 1) / frames)), 2)
            for n, start in enumerate(word_starts)
        )
        return REST if all(value == 1 for value in seen) else CaptionPose(words=seen)
    return REST


def spread_words(tokens: Sequence[str], length: int) -> tuple[int, ...]:
    """Início de cada palavra quando a legenda não tem os tempos (o texto foi editado):
    a duração é dividida pelo tamanho das palavras."""
    total = sum(len(t) + 1 for t in tokens)
    starts, before = [], 0
    for token in tokens:
        starts.append(length * before // max(1, total))
        before += len(token) + 1
    return tuple(starts)


def _wobble(step: int) -> float:
    """Valor entre -1 e 1 que parece solto, mas é sempre o mesmo para o mesmo passo."""
    value = math.sin((step + 1) * 12.9898) * 43758.5453
    return 2 * (value - math.floor(value)) - 1
