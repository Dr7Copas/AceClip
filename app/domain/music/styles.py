"""Estilos fixos da montagem nas batidas: o que acontece em cada corte além do corte seco.

A lista é curta de propósito: cortes secos, pulso (zoom em cada batida) e impacto (pulso e
um fade curto nas batidas mais fortes). "Nos drops" e "no começo do compasso" ficam de fora
enquanto a Etapa 5.1 não os conferir com músicas reais.
"""

from collections.abc import Mapping, Sequence
from enum import StrEnum
from fractions import Fraction

from app.domain.frame_rate import FrameRate
from app.domain.music.montage import Shot
from app.domain.timeline import AnimatedValue, Interpolation, Keyframe, Transition, TransitionKind

PULSE_PERCENT = 8  # o zoom sobe 8% na batida...
PULSE_FRAMES = 6  # ...e volta ao normal nesses quadros
TRANSITION_FRAMES = 6  # fade curto: metade antes da batida, metade depois
STRONG_SHARE = Fraction(1, 4)  # "forte" = entre as 25% batidas mais altas da música
STRONG_SPACING = 3  # no máximo um fade a cada 3 cortes


class MontageStyle(StrEnum):
    CUTS = "cuts"
    PULSE = "pulse"
    IMPACT = "impact"


STYLE_NAMES = {
    MontageStyle.CUTS: "Cortes secos",
    MontageStyle.PULSE: "Pulso (zoom em cada batida)",
    MontageStyle.IMPACT: "Impacto (pulso e fade nas batidas fortes)",
}


def pulse(base: int, shot: Shot, beats: Sequence[int], frame_rate: FrameRate) -> AnimatedValue:
    """Zoom ``base`` com um pulso em cada batida do corte (keyframes no tempo do arquivo,
    sempre em ordem: o retorno é encurtado quando a próxima batida vem logo)."""
    inside = sorted(b for b in set(beats) if shot.start <= b < shot.end)
    peak = round(base * (100 + PULSE_PERCENT) / 100)
    per_frame = frame_rate.frame_duration

    def at(frame: int) -> Fraction:
        return shot.source_in + (frame - shot.start) * per_frame

    keys: list[Keyframe] = []
    if inside and inside[0] > shot.start:
        keys.append(Keyframe(at(shot.start), base, Interpolation.HOLD))
    for index, beat in enumerate(inside):
        following = inside[index + 1] if index + 1 < len(inside) else shot.end
        back = min(PULSE_FRAMES, following - beat - 1)
        if back < 1:
            continue
        keys.append(Keyframe(at(beat), peak))
        keys.append(Keyframe(at(beat + back), base, Interpolation.HOLD))
    return AnimatedValue(base, tuple(keys))


def strong_cuts(
    cuts: Sequence[int], loudness_at: Mapping[int, float], song_loudness: Sequence[float]
) -> frozenset[int]:
    """Cortes que caem nas batidas mais altas da música (heurística: volume de cada batida
    até a próxima), espaçados para o fade não virar rotina."""
    if not song_loudness:
        return frozenset()
    ordered = sorted(song_loudness, reverse=True)
    threshold = ordered[max(0, int(len(ordered) * STRONG_SHARE) - 1)]
    chosen: list[int] = []
    last = -STRONG_SPACING
    for index, cut in enumerate(cuts):
        level = loudness_at.get(cut)
        if level is not None and level >= threshold and index - last >= STRONG_SPACING:
            chosen.append(cut)
            last = index
    return frozenset(chosen)


def fade_fits(
    left: Shot, right: Shot, left_media_end: Fraction, incoming: int, frame_rate: FrameRate
) -> Transition | None:
    """O fade curto no corte entre ``left`` e ``right``, se couber nos dois cortes e houver
    sobra do arquivo além de cada borda (as mesmas regras da timeline); senão ``None``."""
    fade = Transition(TransitionKind.FADE, TRANSITION_FRAMES)
    per_frame = frame_rate.frame_duration
    if left.end != right.start:
        return None
    if incoming + fade.before_right > left.frames or fade.after_left > right.frames:
        return None
    if left.source_in + (left.frames + fade.after_left) * per_frame > left_media_end:
        return None
    if right.source_in - fade.before_right * per_frame < 0:
        return None
    return fade
