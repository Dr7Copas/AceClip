"""A exportação recusa, com o nome, o que o formato v10 guarda e ela ainda não faz."""

from dataclasses import replace
from fractions import Fraction

import pytest
from tests.unit.domain.test_timeline import media

from app.application.commands.timeline import AddMediaToTimeline, execute
from app.application.use_cases import build_render_plan
from app.domain.captions import Caption, CaptionAnimation, CaptionStyle, new_caption_id
from app.domain.export.plan import RenderError
from app.domain.overlays import Overlay, OverlayKind, new_overlay_id
from app.domain.project import AceClipProject
from app.domain.timeline import (
    ClipEffect,
    EffectKind,
    Timeline,
    Transition,
    TransitionKind,
    split_clip,
)


def project(still=False):
    source = media(20)
    if still:
        info = replace(source.info, video=replace(source.info.video, still=True))
        source = replace(source, info=info)
    result = AceClipProject.create("P")
    result.add_media(source)
    execute(result, AddMediaToTimeline(source.media_id))
    return result


def change_first(target, **fields):
    first, *others = target.timeline.tracks
    clips = (replace(first.clips[0], **fields), *first.clips[1:])
    target.set_timeline(Timeline((replace(first, clips=clips), *others)))


def effects(target):
    change_first(target, effects=(ClipEffect(EffectKind.BLUR),))


def transition(target):
    clip = target.timeline.tracks[0].clips[0]
    target.set_timeline(split_clip(target.timeline, clip.clip_id, 60, target.frame_rate))
    change_first(target, transition_out=Transition(TransitionKind.WHIP, 6))


def captions(target):
    target.set_caption_style(CaptionStyle(animation=CaptionAnimation.BOUNCE))
    build_render_plan(target)  # sem legendas, o estilo não muda nada
    media_id = target.media[0].media_id
    target.replace_captions({media_id}, (Caption(new_caption_id(), media_id, 0, 900, "oi"),))


def overlay(target):
    item = Overlay(
        new_overlay_id(), OverlayKind.VIDEO, 0, 30, media_id=target.media[0].media_id,
        source_in=Fraction(1),
    )  # fmt: skip
    target.set_overlays((item,))


@pytest.mark.parametrize(
    ("change", "name"),
    [
        (effects, "efeitos nos clipes"), (transition, "transições novas"),
        (captions, "legendas animadas"), (overlay, "vídeos por cima"),
    ],
)  # fmt: skip
def test_what_is_not_rendered_yet_is_refused_by_name(change, name):
    target = project()
    build_render_plan(target)
    change(target)
    with pytest.raises(RenderError, match=name):
        build_render_plan(target)


def test_photos_are_refused_until_they_can_be_exported():
    with pytest.raises(RenderError, match="fotos na timeline"):
        build_render_plan(project(still=True))
