"""Cada preset do AceClip no vídeo de verdade: sai igual a pôr os ajustes à mão, aparece na
imagem e o quadro parado do preview mostra o que a exportação grava."""

import pytest
from tests.integration.test_caption_style_real import renderer
from tests.integration.test_clip_effects_real import frames
from tests.integration.test_effect_preview_real import difference, gray, moving, videos
from tests.integration.test_render_real import binaries, export, make, project_with

from app.application.commands.timeline import (
    SetColor,
    SetEffects,
    SetTransition,
    SplitClip,
    execute,
)
from app.application.use_cases import build_render_plan, build_still_plan
from app.application.use_cases.auto_motion import MotionPlan, plan_auto_motion
from app.application.use_cases.presets import PresetTarget, plan_preset
from app.domain.captions import Caption, new_caption_id
from app.domain.presets import BUILTIN_PRESETS, PresetPart
from app.domain.project import FrameRate, Resolution
from app.domain.timeline import TrackKind
from app.infrastructure.presets import JsonPresetStore

__all__ = ["binaries", "make"]
pytestmark = pytest.mark.integration


@pytest.mark.parametrize("preset", BUILTIN_PRESETS, ids=lambda p: p.preset_id)
def test_a_builtin_equals_the_same_settings_by_hand(binaries, make, tmp_path, preset):
    path = moving(make, "a.mp4", 4)

    captioned = renderer(binaries)

    def fresh():
        project = project_with(
            binaries, [(path, 90)], rate=FrameRate.FPS_30, resolution=Resolution(640, 360)
        )
        for frame in (30, 60):
            execute(project, SplitClip(videos(project)[-1].clip_id, frame))
        (source,) = project.media_by_id
        captions = (Caption(new_caption_id(), source, 0, 3000, "Boa demais", ()),)
        project.replace_captions({source}, captions)
        return project

    def picture(project, name):
        return frames(binaries, build_render_plan(project), tmp_path / name, captioned)

    plain = picture(fresh(), "plain")

    # passa pelo arquivo, como um preset importado
    store = JsonPresetStore(tmp_path / "presets")
    store.export(preset, tmp_path / "x.acepreset")
    imported = store.read(tmp_path / "x.acepreset")
    project = fresh()
    track = next(t for t in project.timeline.tracks if t.kind is TrackKind.VIDEO)
    result = plan_preset(project, imported, PresetPart, PresetTarget(track_id=track.track_id))
    project.set_timeline(result.timeline)
    project.set_caption_style(result.caption_style)

    hand = fresh()
    ids = [clip.clip_id for clip in videos(hand)]
    if preset.motion:
        (video,) = (t for t in hand.timeline.tracks if t.kind is TrackKind.VIDEO)
        plan = MotionPlan(video.track_id, interval_ms=0, motion=preset.motion)
        hand.set_timeline(plan_auto_motion(hand, {}, plan).timeline)
    for clip_id in ids:
        if preset.color:
            color = preset.color
            execute(hand, SetColor(clip_id, color.brightness, color.contrast, color.saturation))
        if preset.effects is not None:
            execute(hand, SetEffects(clip_id, preset.effects))
    if preset.transition:
        for clip_id in ids[:-1]:
            execute(hand, SetTransition(clip_id, preset.transition.at(FrameRate.FPS_30)))
    if preset.caption_style:
        hand.set_caption_style(preset.caption_style)

    done = picture(project, "preset")
    assert len(done) == 90 and done == picture(hand, "hand")
    assert sum(a != b for a, b in zip(done, plain, strict=True)) >= 85

    result = gray(binaries, export(binaries, project, tmp_path / "f.mp4", engine=captioned))
    for frame in (5, 30, 33, 75):
        still = captioned.render_still(build_still_plan(project, frame), tmp_path / "q")
        assert difference(gray(binaries, still)[0], result[frame]) < 6, frame
