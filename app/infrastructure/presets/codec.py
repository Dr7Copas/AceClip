"""``.acepreset``: JSON estrito, com versão própria (independente do formato do projeto).

Dentro do AceClip o arquivo guarda o caminho da tabela de cores e da fonte do usuário. O que
sai para outra pessoa leva só o nome delas: o caminho mostra o nome da conta do Windows. E o que
vem de fora também é lido só pelo nome, porque um caminho de rede faria o PC procurar o servidor
de quem escreveu o arquivo."""

import json
from pathlib import Path, PureWindowsPath
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, StrictBool, StrictInt, StrictStr, ValidationError

from app.domain.captions import (
    CaptionAnimation,
    CaptionBackground,
    CaptionPosition,
    CaptionSize,
    CaptionStyle,
)
from app.domain.errors import DomainValidationError
from app.domain.motion import MotionSettings
from app.domain.presets import ColorLook, Preset, PresetError, TransitionLook
from app.domain.timeline import AnimatedValue, ClipEffect, Direction, EffectKind, TransitionKind

FORMAT_NAME = "AceClip Preset"
FORMAT_VERSION = 1
INVALID = "Este arquivo não é um preset válido do AceClip."
NEWER = "Este preset foi feito numa versão mais nova do AceClip. Atualize o app para usá-lo."


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class EffectV1(_Strict):
    kind: Literal["shake", "glitch", "vhs", "blur", "vignette", "lut"]
    amount: StrictInt
    speed: StrictInt
    file: StrictStr | None


class ColorV1(_Strict):
    brightness: StrictInt
    contrast: StrictInt
    saturation: StrictInt


class MotionV1(_Strict):
    zoom_percent: StrictInt
    shake: StrictInt
    duration_ms: StrictInt


class TransitionV1(_Strict):
    kind: Literal[
        "fade", "wipe", "slide", "fade_black", "flash", "zoom", "pixelate", "circle", "blur",
        "whip", "spin", "glitch", "rgb_split", "light", "distort",
        "gray", "dissolve", "circle_close", "clock", "diagonal", "doors_open", "doors_close",
        "squeeze", "window", "smooth", "cover", "reveal", "wind", "blinds", "punch", "shake",
        "flip", "tv_off", "split", "film_burn", "diamond", "heart", "star", "checker", "dots",
        "spiral", "liquid", "ink",
    ]  # fmt: skip
    duration_ms: StrictInt
    direction: Literal["left", "right", "up", "down"]


class CaptionStyleV1(_Strict):
    font: StrictStr
    font_file: StrictStr | None
    size: Literal["small", "medium", "large"]
    position: Literal["bottom", "middle", "top"]
    text_color: StrictStr
    highlight: StrictStr | None
    background: Literal["outline", "box", "none"]
    uppercase: StrictBool
    animation: Literal[
        "none", "word_by_word", "bounce", "beat", "shake", "zoom", "typewriter"
    ]  # fmt: skip
    animation_speed: StrictInt
    animation_intensity: StrictInt
    scale: StrictInt
    offset_y: StrictInt
    spacing: StrictInt
    glow: StrictStr | None
    shadow: StrictInt | None
    emphasis: StrictStr


class PresetV1(_Strict):
    format_name: Literal["AceClip Preset"]
    format_version: Literal[1]
    name: StrictStr
    description: StrictStr
    effects: list[EffectV1] | None
    color: ColorV1 | None
    motion: MotionV1 | None
    transition: TransitionV1 | None
    caption_style: CaptionStyleV1 | None


def encode(preset: Preset, *, portable: bool) -> bytes:
    def file(path: Path | None) -> str | None:
        return None if path is None else path.name if portable else str(path)

    color, motion, change = preset.color, preset.motion, preset.transition
    document: dict[str, Any] = {
        "format_name": FORMAT_NAME,
        "format_version": FORMAT_VERSION,
        "name": preset.name,
        "description": preset.description,
        "effects": None if preset.effects is None else [
            {"kind": e.kind.value, "amount": e.amount.base, "speed": e.speed, "file": file(e.file)}
            for e in preset.effects
        ],
        "color": color and {n: getattr(color, n) for n in ColorV1.model_fields},
        "motion": motion and {n: getattr(motion, n) for n in MotionV1.model_fields},
        "transition": change and {
            "kind": change.kind.value, "duration_ms": change.duration_ms,
            "direction": change.direction.value,
        },
        "caption_style": None,
    }  # fmt: skip
    style = preset.caption_style
    if style is not None:
        names = CaptionStyleV1.model_fields.keys() - {"font_file"}
        values = {
            name: getattr(style, name) for name in CaptionStyleV1.model_fields if name in names
        }
        document["caption_style"] = {**values, "font_file": file(style.font_path)}
    return json.dumps(document, ensure_ascii=False, indent=2).encode("utf-8")


def decode(data: bytes, preset_id: str, *, trusted: bool) -> Preset:
    """``trusted``: gravado por este AceClip, com caminhos. Levanta ``PresetError``."""
    try:
        raw = json.loads(data.decode("utf-8-sig"))
    except (ValueError, RecursionError) as error:
        raise PresetError(INVALID) from error
    if not isinstance(raw, dict) or raw.get("format_name") != FORMAT_NAME:
        raise PresetError(INVALID)
    version = raw.get("format_version")
    if isinstance(version, int) and not isinstance(version, bool) and version > FORMAT_VERSION:
        raise PresetError(NEWER)
    try:
        return _to_preset(PresetV1.model_validate(raw), preset_id, trusted)
    except (ValidationError, DomainValidationError) as error:
        raise PresetError(INVALID) from error


def _to_preset(document: PresetV1, preset_id: str, trusted: bool) -> Preset:
    def file(text: str | None) -> Path | None:
        if text is None:
            return None
        name = text if trusted else PureWindowsPath(text).name
        if not name or (not trusted and ":" in name):
            raise DomainValidationError("Nome de arquivo inválido")
        return Path(name)

    effects = document.effects
    style = document.caption_style
    change = document.transition
    return Preset(
        preset_id,
        document.name,
        document.description,
        None if effects is None else tuple(
            ClipEffect(EffectKind(e.kind), AnimatedValue(e.amount), e.speed, file(e.file))
            for e in effects
        ),
        document.color and ColorLook(**document.color.model_dump()),
        document.motion and MotionSettings(**document.motion.model_dump()),
        change and TransitionLook(
            TransitionKind(change.kind), change.duration_ms, Direction(change.direction)
        ),
        style and CaptionStyle(
            style.font, CaptionSize(style.size), CaptionPosition(style.position),
            style.text_color, style.highlight, CaptionBackground(style.background),
            style.uppercase, file(style.font_file), CaptionAnimation(style.animation),
            style.animation_speed, style.animation_intensity, style.scale, style.offset_y,
            style.spacing, style.glow, style.shadow, style.emphasis,
        ),
    )  # fmt: skip
