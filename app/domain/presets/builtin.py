"""Presets que vêm com o AceClip: só ajustes dele, sem arquivos nem sons."""

from app.domain.captions import (
    CaptionAnimation,
    CaptionBackground,
    CaptionPosition,
    CaptionSize,
    CaptionStyle,
)
from app.domain.motion import MotionSettings
from app.domain.presets.model import ColorLook, Preset, TransitionLook
from app.domain.timeline import AnimatedValue, ClipEffect, Direction, EffectKind, TransitionKind


def _effect(kind: EffectKind, amount: int, speed: int = 100) -> ClipEffect:
    return ClipEffect(kind, AnimatedValue(amount), speed)


BUILTIN_PRESETS: tuple[Preset, ...] = (
    Preset(
        "aceclip-gaming-impact", "Gaming Impact",
        "Cores fortes, golpe de zoom com tremida nos cortes, chicote rápido e legendas grandes "
        "que batem com a fala.",
        color=ColorLook(contrast=12, saturation=25),
        motion=MotionSettings(zoom_percent=25, shake=5, duration_ms=400),
        transition=TransitionLook(TransitionKind.WHIP, 250),
        caption_style=CaptionStyle(
            "Anton", CaptionSize.LARGE, highlight="#FFE600", uppercase=True,
            animation=CaptionAnimation.BEAT, animation_intensity=70),
        builtin=True,
    ),
    Preset(
        "aceclip-cinematic-hit", "Cinematic Hit",
        "Contraste com cores contidas, cantos escuros, zoom lento nos cortes, passagem pelo "
        "preto e legendas discretas.",
        effects=(_effect(EffectKind.VIGNETTE, 45),),
        color=ColorLook(brightness=-4, contrast=18, saturation=-18),
        motion=MotionSettings(zoom_percent=8, duration_ms=1500),
        transition=TransitionLook(TransitionKind.FADE_BLACK, 700),
        caption_style=CaptionStyle(
            "Bahnschrift", CaptionSize.SMALL, highlight=None, background=CaptionBackground.NONE,
            spacing=5, shadow=40),
        builtin=True,
    ),
    Preset(
        "aceclip-glitch", "Glitch",
        "Falhas digitais e cores um pouco mais fortes no clipe, cores separadas no corte e "
        "legendas tremidas com brilho.",
        effects=(_effect(EffectKind.GLITCH, 45),),
        color=ColorLook(contrast=10, saturation=10),
        transition=TransitionLook(TransitionKind.RGB_SPLIT, 350),
        caption_style=CaptionStyle(
            "Bahnschrift", highlight="#FF4FA3", background=CaptionBackground.NONE,
            animation=CaptionAnimation.SHAKE, animation_intensity=40, glow="#00E5FF"),
        builtin=True,
    ),
    Preset(
        "aceclip-viral-captions", "Viral Captions",
        "Só as legendas: palavra por palavra, grandes e no meio da tela. Não mexe nos clipes.",
        caption_style=CaptionStyle(
            "Arial Black", CaptionSize.LARGE, CaptionPosition.MIDDLE, highlight="#FFE600",
            uppercase=True, animation=CaptionAnimation.WORD_BY_WORD),
        builtin=True,
    ),
    Preset(
        "aceclip-fita-antiga", "Fita antiga",
        "Imagem de fita VHS, cores lavadas e um clarão no corte.",
        effects=(_effect(EffectKind.VHS, 55), _effect(EffectKind.VIGNETTE, 30)),
        color=ColorLook(brightness=4, contrast=-8, saturation=-20),
        transition=TransitionLook(TransitionKind.FLASH, 300),
        builtin=True,
    ),
    Preset(
        "aceclip-vlog-suave", "Vlog suave",
        "Cores um pouco mais vivas, zoom leve nos cortes e deslize curto.",
        color=ColorLook(brightness=3, contrast=5, saturation=12),
        motion=MotionSettings(zoom_percent=6, duration_ms=900),
        transition=TransitionLook(TransitionKind.SLIDE, 350, Direction.LEFT),
        builtin=True,
    ),
)  # fmt: skip
