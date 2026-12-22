"""Aplicar presets (9.15): só as partes escolhidas, num estado só, contando o que não coube."""

from dataclasses import replace
from fractions import Fraction

import pytest
from tests.unit.application.test_photo_clips import photo
from tests.unit.domain.test_timeline import media

from app.application.commands.timeline import AddMediaToTimeline, SetSpeed, execute
from app.application.use_cases import presets as presets_module
from app.application.use_cases.presets import (
    PresetTarget,
    PresetUseCases,
    clip_look,
    missing_files,
    plan_preset,
    video_of,
)
from app.domain.captions import DEFAULT_CAPTION_STYLE, CaptionStyle
from app.domain.errors import DomainValidationError
from app.domain.motion import MotionSettings
from app.domain.presets import (
    BUILTIN_PRESETS,
    ColorLook,
    Preset,
    PresetError,
    PresetPart,
    TransitionLook,
    free_name,
)
from app.domain.project import AceClipProject, FrameRate
from app.domain.timeline import (
    AnimatedValue,
    ClipEffect,
    EffectKind,
    Keyframe,
    Timeline,
    TrackKind,
    Transition,
    TransitionKind,
)

GAMING = BUILTIN_PRESETS[0]
ALL = tuple(PresetPart)


def project_with(count=3, rate=30, spare=2, frames=90):
    project = AceClipProject.create("P", FrameRate(rate))
    source = media(20)
    project.add_media(source)
    for _ in range(count):
        execute(project, AddMediaToTimeline(source.media_id, None, Fraction(spare), frames))
    return project


def track_of(project):
    return next(t for t in project.timeline.tracks if t.kind is TrackKind.VIDEO)


def clips(timeline):
    return next(t for t in timeline.tracks if t.kind is TrackKind.VIDEO).clips


def change(project, index, **values):
    track = track_of(project)
    found = tuple(replace(c, **values) if i == index else c for i, c in enumerate(track.clips))
    tracks = (replace(t, clips=found) if t is track else t for t in project.timeline.tracks)
    project.set_timeline(Timeline(tuple(tracks)))


def whole(project):
    return PresetTarget(track_id=track_of(project).track_id)


@pytest.mark.parametrize("rate", [30, 60])
def test_a_whole_track_gets_every_part(rate):
    project = project_with(rate=rate, frames=3 * rate)
    result = plan_preset(project, GAMING, ALL, whole(project))
    found = clips(result.timeline)
    assert [c.saturation for c in found] == [AnimatedValue(25)] * 3
    assert [c.zoom.animated for c in found] == [False, True, True]  # nos cortes
    assert [c.transition_out and c.transition_out.duration for c in found] == [
        round(rate / 4 + 0.01), round(rate / 4 + 0.01), None,
    ]  # fmt: skip
    assert result.caption_style == GAMING.caption_style
    assert (result.clips, result.moving, result.transitions, result.transitions_skipped) == (
        3, 2, 2, 0,
    )  # fmt: skip
    audio = [t.clips for t in project.timeline.tracks if t.kind is TrackKind.AUDIO]
    assert [t.clips for t in result.timeline.tracks if t.kind is TrackKind.AUDIO] == audio


def test_one_clip_leaves_the_others_alone():
    project = project_with()
    before = clips(project.timeline)
    result = plan_preset(project, GAMING, ALL, PresetTarget(before[0].clip_id))
    after = clips(result.timeline)
    assert after[1:] == before[1:]
    assert after[0].zoom.animated and after[0].transition_out is not None


def test_only_the_chosen_parts_change():
    project = project_with()
    before = clips(project.timeline)
    result = plan_preset(project, GAMING, [PresetPart.COLOR], whole(project))
    pairs = zip(clips(result.timeline), before, strict=True)
    back = [replace(c, contrast=b.contrast, saturation=b.saturation) for c, b in pairs]
    assert back == list(before)
    assert result.caption_style == DEFAULT_CAPTION_STYLE and not result.captions


def test_captions_need_no_clip():
    project = project_with(0)
    result = plan_preset(project, GAMING, [PresetPart.CAPTIONS], PresetTarget())
    assert result.captions and result.timeline == project.timeline
    with pytest.raises(DomainValidationError, match="Selecione um clipe"):
        plan_preset(project, GAMING, ALL, PresetTarget())


def test_an_empty_list_of_effects_removes_and_none_does_not():
    project = project_with(1)
    change(project, 0, effects=(ClipEffect(EffectKind.BLUR),))
    clean = Preset("x", "Limpo", effects=())
    assert clips(plan_preset(project, clean, ALL, whole(project)).timeline)[0].effects == ()
    kept = Preset("x", "Cor", color=ColorLook(5))
    assert clips(plan_preset(project, kept, ALL, whole(project)).timeline)[0].effects


def test_a_locked_track_is_refused_and_nothing_changes():
    project = project_with()
    track = track_of(project)
    locked = tuple(
        replace(t, locked=True) if t is track else t for t in project.timeline.tracks
    )  # fmt: skip
    project.set_timeline(Timeline(locked))
    for part in (PresetPart.COLOR, PresetPart.TRANSITION, PresetPart.MOTION):
        with pytest.raises(DomainValidationError, match="travada"):
            plan_preset(project, GAMING, [part], whole(project))


def test_no_cut_and_no_room_are_reported():
    alone = project_with(1)
    for target in (whole(alone), PresetTarget(clips(alone.timeline)[0].clip_id)):
        result = plan_preset(alone, GAMING, [PresetPart.TRANSITION], target)
        assert result.no_cuts == (target.track_id is not None)
        assert result.no_cut_after == (target.clip_id is not None)
        assert result.timeline == alone.timeline
    tight = project_with(2, spare=0)
    for target in (whole(tight), PresetTarget(clips(tight.timeline)[0].clip_id)):
        result = plan_preset(tight, GAMING, [PresetPart.TRANSITION], target)
        assert (result.transitions, result.transitions_skipped) == (0, 1)
        assert result.timeline == tight.timeline


def test_an_old_transition_that_no_longer_fits_is_reported():
    """No clipe de 20 quadros, a nova (12 de cada lado) entra no primeiro corte, não cabe no
    segundo e não deixa lugar para a antiga de lá (9)."""
    project = AceClipProject.create("P", FrameRate(30))
    source = media(20)
    project.add_media(source)
    for length in (90, 20, 90):
        execute(project, AddMediaToTimeline(source.media_id, None, Fraction(2), length))
    old = Transition(TransitionKind.CIRCLE, 18)
    change(project, 1, transition_out=old)
    new = Preset("x", "T", transition=TransitionLook(TransitionKind.WHIP, 800))
    result = plan_preset(project, new, ALL, whole(project))
    kept = [c.transition_out for c in clips(result.timeline)[:2]]
    assert (result.transitions, result.transitions_skipped, result.transitions_dropped) == (1, 1, 1)
    assert kept[0] is not None and kept[1] is None


@pytest.mark.parametrize("one", [True, False])
def test_an_animated_clip_is_only_replaced_when_asked(one):
    project = project_with()
    clip = clips(project.timeline)[1]
    change(project, 1, zoom=AnimatedValue(100, (Keyframe(clip.source_in, 130),)))
    target = PresetTarget(clip.clip_id) if one else whole(project)
    kept = plan_preset(project, GAMING, [PresetPart.MOTION], target)
    assert kept.already_moving == 1
    assert clips(kept.timeline)[1] == clips(project.timeline)[1]
    changed = plan_preset(project, GAMING, [PresetPart.MOTION], target, replace_motion=True)
    assert changed.already_moving == 0 and len(clips(changed.timeline)[1].zoom.keyframes) > 1
    # aplicar de novo não soma
    project.set_timeline(changed.timeline)
    again = plan_preset(project, GAMING, [PresetPart.MOTION], target, replace_motion=True)
    assert again.timeline == changed.timeline


def test_reading_a_clip_turns_keyframes_into_the_value_at_the_cursor():
    project = project_with(2)
    clip = clips(project.timeline)[0]
    start = clip.source_in
    ramp = AnimatedValue(0, (Keyframe(start, 0), Keyframe(start + 2, 100)))
    change(project, 0, effects=(ClipEffect(EffectKind.BLUR, ramp),), contrast=AnimatedValue(7))
    look = clip_look(project, clips(project.timeline)[0], 30)
    assert look.effects == (ClipEffect(EffectKind.BLUR, AnimatedValue(50)),)
    assert look.color == ColorLook(0, 7, 0) and look.transition is None and look.had_keyframes
    outside = clip_look(project, clips(project.timeline)[0], 500)
    assert outside.effects[0].amount.base == 0
    sound = next(c for c in project.timeline.clips() if c.kind is TrackKind.AUDIO)
    assert video_of(project, sound.clip_id).kind is TrackKind.VIDEO
    assert video_of(project, "sumiu") is None


def test_saving_a_look_and_applying_gives_it_back():
    project = project_with()
    execute(project, SetSpeed(clips(project.timeline)[0].clip_id, Fraction(1)))
    applied = plan_preset(project, GAMING, ALL, whole(project))
    project.set_timeline(applied.timeline)
    look = clip_look(project, clips(project.timeline)[0], 0)
    assert look.color == GAMING.color and look.transition.kind is TransitionKind.WHIP
    # 250 ms a 30 quadros são 7 ou 8 quadros: a volta fica a menos de meio quadro
    assert abs(look.transition.duration_ms - 250) <= 17


def test_a_missing_or_bad_file_is_refused(tmp_path):
    project = project_with(1)
    lut = ClipEffect(EffectKind.LUT, file=tmp_path / "cor.cube")
    preset = Preset("x", "LUT", effects=(lut,), color=ColorLook(5))
    assert missing_files(preset, ALL) == [(PresetPart.EFFECTS, lut.file)]
    assert missing_files(preset, [PresetPart.COLOR]) == []
    with pytest.raises(DomainValidationError, match=r"cor\.cube"):
        plan_preset(project, preset, ALL, whole(project))
    plan_preset(project, preset, [PresetPart.COLOR], whole(project))
    lut.file.write_text("nada", encoding="utf-8")
    with pytest.raises(DomainValidationError, match=r"cor\.cube"):
        plan_preset(project, preset, ALL, whole(project))


def test_what_a_preset_refuses():
    for wrong in (
        {}, {"name": "  ", "color": ColorLook()}, {"motion": MotionSettings(0)},
        {"effects": (ClipEffect(EffectKind.BLUR, AnimatedValue(1, (Keyframe(1, 2),))),)},
        {"name": "x" * 61, "color": ColorLook()}, {"color": (1, 2, 3)},
    ):  # fmt: skip
        with pytest.raises(DomainValidationError):
            Preset(**{"preset_id": "x", "name": "N", **wrong})
    with pytest.raises(DomainValidationError):
        ColorLook(101)
    with pytest.raises(DomainValidationError):
        TransitionLook(TransitionKind.FADE, 0)


class MemoryStore:
    def __init__(self):
        self.kept, self.incoming = {}, None

    def load(self):
        return list(self.kept.values())

    def save(self, preset):
        self.kept[preset.preset_id] = preset

    def delete(self, preset_id):
        del self.kept[preset_id]

    def export(self, preset, target):
        self.exported = (preset, target)

    def read(self, path):
        return self.incoming


def test_builtins_are_copied_not_changed_and_names_do_not_repeat():
    use = PresetUseCases(MemoryStore())
    assert len({p.preset_id for p in BUILTIN_PRESETS}) == len(BUILTIN_PRESETS)
    copy = use.duplicate(GAMING)
    assert copy.name == "Gaming Impact (2)" and not copy.builtin
    edited = use.save(replace(copy, color=ColorLook(1)))
    assert edited.preset_id == copy.preset_id and edited.name == copy.name
    assert [p for p in use.all() if not p.builtin] == [edited]
    with pytest.raises(PresetError):
        use.delete(GAMING)
    use.delete(edited)
    assert use.all() == list(BUILTIN_PRESETS)
    with pytest.raises(PresetError):
        PresetUseCases(None).save(GAMING)
    assert len(free_name("x" * 60, {"X" * 60})) == 60


def test_an_imported_preset_finds_its_files(tmp_path):
    store = MemoryStore()
    font = tmp_path / "lib" / "abc.ttf"
    use = PresetUseCases(
        store, lambda: [("Bangers", font)], lambda path: path.read_text(encoding="utf-8")
    )
    style = CaptionStyle("Bangers", font_path=type(font)("Bangers.ttf"))
    lut = ClipEffect(EffectKind.LUT, file=type(font)("cor.cube"))
    store.incoming = Preset("a" * 32, "De fora", effects=(lut,), caption_style=style)
    found = use.bring(tmp_path / "x.acepreset")
    assert found.font_file == font and found.lut == lut.file  # a tabela ainda falta
    assert missing_files(found, [PresetPart.EFFECTS])
    (tmp_path / "cor.cube").write_text("x")
    beside = tmp_path / "Bangers.ttf"
    beside.write_text("Outra")  # mesmo nome de arquivo, outra família
    found = use.bring(tmp_path / "x.acepreset")
    assert found.lut == tmp_path / "cor.cube" and found.font_file == font
    beside.write_text("Bangers")
    assert use.bring(tmp_path / "x.acepreset").font_file == beside


def test_a_table_is_read_again_only_if_it_changes(tmp_path, monkeypatch):
    read = []
    monkeypatch.setattr(presets_module, "check_lut_file", lambda path: read.append(path))
    project, lut = project_with(1), tmp_path / "cor.cube"
    lut.write_text("a")
    preset = Preset("x", "L", effects=(ClipEffect(EffectKind.LUT, file=lut),))
    plan_preset(project, preset, ALL, whole(project))
    plan_preset(project, preset, ALL, whole(project))
    assert len(read) == 1
    lut.write_text("ab")
    plan_preset(project, preset, ALL, whole(project))
    assert len(read) == 2


def test_a_single_clip_that_is_fast_a_photo_or_too_short():
    motion = [PresetPart.MOTION]
    project = project_with(1)
    execute(project, SetSpeed(clips(project.timeline)[0].clip_id, Fraction(2)))
    clip = clips(project.timeline)[0]
    moved = clips(plan_preset(project, GAMING, motion, PresetTarget(clip.clip_id)).timeline)[0]
    frames = [moved.frame_at(k.time, project.frame_rate) for k in moved.zoom.keyframes]
    assert frames[0] == clip.start and max(frames) == clip.start + 12  # 0,4 s na timeline

    project = AceClipProject.create("P", FrameRate(30))
    source = photo()
    project.add_media(source)
    execute(project, AddMediaToTimeline(source.media_id))
    (picture,) = clips(project.timeline)
    result = plan_preset(project, GAMING, ALL, PresetTarget(picture.clip_id))
    assert result.moving == 1 and result.clips == 1 and result.no_cut_after
    project.set_timeline(result.timeline)  # o projeto aceita

    project = project_with(1, frames=2)
    tiny = clips(project.timeline)[0]
    result = plan_preset(project, GAMING, motion, PresetTarget(tiny.clip_id))
    assert result.too_short and result.timeline == project.timeline
