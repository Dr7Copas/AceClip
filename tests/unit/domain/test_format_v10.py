"""Regras do que o formato v10 acrescenta: efeitos, legendas animadas, vídeo por cima e foto."""

from dataclasses import replace
from fractions import Fraction
from pathlib import Path

import pytest
from tests.unit.domain.test_timeline import media

from app.domain.captions import DEFAULT_CAPTION_STYLE
from app.domain.errors import DomainValidationError
from app.domain.media import VideoStreamInfo
from app.domain.overlays import Overlay, OverlayBlend, OverlayKind, new_overlay_id
from app.domain.project import AceClipProject
from app.domain.timeline import AnimatedValue, Clip, ClipEffect, EffectKind, TrackKind, new_id


def clip(kind=TrackKind.VIDEO, **fields):
    return Clip(new_id(), new_id(), kind, 0, 0, 30, **fields)


def smoke(source, **fields):
    fields = {"media_id": source.media_id, "source_in": Fraction(1)} | fields
    return Overlay(new_overlay_id(), OverlayKind.VIDEO, 0, 30, **fields)


def test_effects_are_ordered_and_only_for_video():
    effects = (ClipEffect(EffectKind.BLUR), ClipEffect(EffectKind.LUT, file=Path("a.CUBE")))
    assert clip(effects=effects).effects == effects and clip().effects == ()
    with pytest.raises(DomainValidationError, match="de vídeo"):
        clip(TrackKind.AUDIO, effects=effects)
    with pytest.raises(DomainValidationError, match="de cada tipo"):
        clip(effects=(ClipEffect(EffectKind.BLUR), ClipEffect(EffectKind.BLUR)))


@pytest.mark.parametrize(
    "fields",
    [
        dict(kind="blur"),
        dict(kind=EffectKind.BLUR, amount=AnimatedValue(101)),
        dict(kind=EffectKind.BLUR, amount=50),
        dict(kind=EffectKind.SHAKE, speed=5),
        dict(kind=EffectKind.SHAKE, speed=True),
        dict(kind=EffectKind.BLUR, file=Path("a.cube")),
        dict(kind=EffectKind.LUT),
        dict(kind=EffectKind.LUT, file=Path("a.png")),
    ],
)
def test_invalid_effects_are_refused(fields):
    with pytest.raises(DomainValidationError):
        ClipEffect(**fields)


@pytest.mark.parametrize(
    "fields",
    [
        dict(animation="bounce"), dict(animation_speed=24), dict(animation_intensity=101),
        dict(scale=49), dict(offset_y=51), dict(spacing=51), dict(glow="azul"),
        dict(shadow=-1), dict(shadow=True),
    ],
)  # fmt: skip
def test_invalid_caption_fields_are_refused(fields):
    with pytest.raises(DomainValidationError):
        replace(DEFAULT_CAPTION_STYLE, **fields)


def test_video_overlay_needs_a_video_of_the_project():
    source = media(10)
    project = AceClipProject.create("P")
    with pytest.raises(DomainValidationError, match="não está no projeto"):
        project.set_overlays((smoke(source),))
    project.add_media(source)
    with pytest.raises(DomainValidationError, match="passa do fim"):
        project.set_overlays((smoke(source, source_in=source.info.duration),))
    before = project.state()
    project.set_overlays((smoke(source, loop=True, blend=OverlayBlend.SCREEN),))
    with pytest.raises(DomainValidationError, match="por cima do vídeo"):
        project.remove_media(source.media_id)
    with_video = project.state()
    with pytest.raises(DomainValidationError, match="não está no projeto"):
        project.restore(replace(with_video, media=()))
    project.restore(before)
    project.remove_media(source.media_id)
    assert project.media == ()


@pytest.mark.parametrize(
    "fields",
    [dict(media_id=None), dict(media_id="x"), dict(blend="screen"), dict(loop=1), dict(fill=1)],
)
def test_invalid_video_overlays_are_refused(fields):
    with pytest.raises(DomainValidationError):
        smoke(media(10), **fields)


def test_text_does_not_take_video_options():
    with pytest.raises(DomainValidationError, match="de vídeo por cima"):
        Overlay(new_overlay_id(), OverlayKind.TEXT, 0, 9, text="oi", loop=True)


def test_still_must_be_a_boolean():
    assert VideoStreamInfo(0, "png", 10, 10, still=True).still
    with pytest.raises(DomainValidationError):
        VideoStreamInfo(0, "png", 10, 10, still=1)
