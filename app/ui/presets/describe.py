"""Como cada parte de um preset aparece escrita para o usuário."""

from app.application.use_cases.presets import AppliedPreset
from app.domain.captions import CaptionAnimation, CaptionStyle
from app.domain.motion import MotionSettings
from app.domain.presets import ColorLook, Preset, PresetPart, TransitionLook
from app.domain.timeline import EffectKind
from app.ui.captions.style_motion import ANIMATIONS
from app.ui.screens.effects_section import EFFECT_CHOICES
from app.ui.screens.transition_section import TRANSITION_CHOICES

TITLES = {
    PresetPart.EFFECTS: "Efeitos",
    PresetPart.COLOR: "Cor",
    PresetPart.MOTION: "Zoom e tremida",
    PresetPart.TRANSITION: "Transição",
    PresetPart.CAPTIONS: "Legendas do projeto inteiro",
}
_EFFECTS = {kind: name for kind, name, _tip in EFFECT_CHOICES}
_TRANSITIONS = {kind: name for name, kind in TRANSITION_CHOICES}
_ANIMATIONS = {kind: name for name, kind in ANIMATIONS}


def seconds(milliseconds: int) -> str:
    return f"{milliseconds / 1000:.2f}".rstrip("0").rstrip(".").replace(".", ",") + " s"


def effects_text(effects) -> str:
    if not effects:
        return "tira os efeitos do clipe"
    found = []
    for effect in effects:
        name = effect.file.name if effect.kind is EffectKind.LUT else _EFFECTS[effect.kind]
        found.append(f"{name} {effect.amount.base}%")
    return ", ".join(found)


def color_text(color: ColorLook) -> str:
    values = (("brilho", color.brightness), ("contraste", color.contrast),
              ("saturação", color.saturation))  # fmt: skip
    changed = [f"{name} {value:+d}" for name, value in values if value]
    return ", ".join(changed) or "volta ao normal"


def motion_text(motion: MotionSettings) -> str:
    parts = [f"zoom de {motion.zoom_percent}%"] if motion.zoom_percent else []
    if motion.shake:
        parts.append(f"tremida {motion.shake}")
    return f"{' e '.join(parts)}, por {seconds(motion.duration_ms)}"


def transition_text(transition: TransitionLook) -> str:
    return f"{_TRANSITIONS[transition.kind]}, {seconds(transition.duration_ms)}"


def captions_text(style: CaptionStyle) -> str:
    animated = style.animation is not CaptionAnimation.NONE
    return f"{style.font}, {_ANIMATIONS[style.animation].lower() if animated else 'sem animação'}"


_WRITERS = {
    PresetPart.EFFECTS: effects_text,
    PresetPart.COLOR: color_text,
    PresetPart.MOTION: motion_text,
    PresetPart.TRANSITION: transition_text,
    PresetPart.CAPTIONS: captions_text,
}


def part_text(preset: Preset, part: PresetPart) -> str:
    return _WRITERS[part](getattr(preset, part.value))


def count(number: int, one: str, many: str) -> str:
    return f"1 {one}" if number == 1 else f"{number} {many}"


def result_text(result: AppliedPreset) -> str:
    """O que vai mudar, e o que ficou de fora e por quê."""
    parts = []
    if result.clips:
        parts.append(f"Cor ou efeitos em {count(result.clips, 'clipe', 'clipes')}.")
    if result.moving:
        parts.append(f"Movimento em {count(result.moving, 'clipe', 'clipes')}.")
    if result.transitions:
        parts.append(f"Transição em {count(result.transitions, 'corte', 'cortes')}.")
    if result.captions:
        parts.append("Estilo das legendas trocado.")
    if result.limited:
        limited = count(result.limited, "clipe", "clipes")
        parts.append(f"Em {limited}, o zoom parou no máximo de 400%.")
    if result.no_cut_after:
        parts.append("Sem transição: não há outro clipe encostado depois.")
    if result.no_cuts:
        parts.append("A trilha não tem cortes: sem transição nem movimento.")
    if result.too_short:
        parts.append("Sem movimento: o clipe é curto demais.")
    if result.transitions_skipped:
        skipped = count(result.transitions_skipped, "corte", "cortes")
        parts.append(f"Em {skipped}, a transição não cabe: falta sobra da gravação.")
    if result.transitions_dropped:
        dropped = count(result.transitions_dropped, "deles perde", "deles perdem")
        parts.append(f"{dropped} a transição antiga, que deixou de caber.")
    if result.crowded:
        crowded = count(result.crowded, "corte", "cortes")
        parts.append(f"Sem movimento em {crowded}, perto demais de outro.")
    if result.already_moving:
        moving = count(result.already_moving, "clipe já tem", "clipes já têm")
        parts.append(f"{moving} movimento próprio: sem mudança.")
    return " ".join(parts) or "Nada a mudar."
