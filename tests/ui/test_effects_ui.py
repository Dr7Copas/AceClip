"""Seção "Efeitos" do painel ligada aos comandos (janela de verdade, serviços falsos)."""

from tests.ui.test_main_window import (
    audio_clip,
    clip_on_timeline,
    new_requests,
    services,
    settings_choices,
    timeline_clips,
    window,
)
from tests.unit.domain.test_cube import rows

from app.application.commands.timeline import SplitClip
from app.domain.timeline import AnimatedValue, EffectKind

__all__ = ["new_requests", "services", "settings_choices", "window"]  # fixtures reaproveitadas


def effects(window, index=0):
    return timeline_clips(window)[index].effects


def test_an_effect_is_checked_tuned_and_undone(qtbot, window, new_requests, prompts, tmp_path):
    inspector, view = clip_on_timeline(qtbot, window, new_requests, prompts, tmp_path)
    section = inspector.effects
    shake = section.rows[EffectKind.SHAKE]
    assert not section.isHidden() and shake.details.isHidden() and effects(window) == ()

    shake.check.click()
    assert [e.kind for e in effects(window)] == [EffectKind.SHAKE]
    assert not shake.details.isHidden()
    assert window.undo_action.text() == "&Desfazer: ajustar efeitos"

    slider = shake.amount.slider
    slider.setSliderDown(True)
    slider.setValue(60)
    slider.setValue(80)
    assert effects(window)[0].amount == AnimatedValue(50)  # arrastando, só o número
    slider.setSliderDown(False)  # emite sliderReleased
    shake.speed.slider.setValue(200)
    assert (effects(window)[0].amount.base, effects(window)[0].speed) == (80, 200)
    window.undo_action.trigger()
    assert (effects(window)[0].amount.base, effects(window)[0].speed) == (80, 100)
    assert shake.speed.slider.value() == 100

    view.select(audio_clip(window).clip_id)
    assert section.isHidden()
    view.select(timeline_clips(window)[0].clip_id)
    shake.check.click()
    assert effects(window) == ()


def test_keyframes_follow_the_cursor_and_stay_out_of_the_other_clips(
    qtbot, window, new_requests, prompts, tmp_path
):
    inspector, view = clip_on_timeline(qtbot, window, new_requests, prompts, tmp_path)  # 25 fps
    section = inspector.effects
    blur = section.rows[EffectKind.BLUR]
    blur.check.click()
    view.set_playhead(25)
    blur.key.click()
    view.set_playhead(75)
    blur.amount.slider.setValue(0)
    keys = effects(window)[0].amount.keyframes
    assert [(k.time, k.value) for k in keys] == [(1, 50), (3, 0)]
    view.set_playhead(50)
    assert blur.amount.slider.value() == 25 and not blur.key.isChecked()

    clip_id = timeline_clips(window)[0].clip_id
    window.workspace.run_timeline(SplitClip(clip_id, 100))
    view.select(clip_id)
    section.everywhere_button.click()
    videos = window.workspace.document.project.timeline.tracks[0].clips
    assert [c.effects[0].amount for c in videos] == [AnimatedValue(25)] * 2
    section.clear_button.click()
    videos = window.workspace.document.project.timeline.tracks[0].clips
    assert [c.effects for c in videos] == [(), ()]


def test_a_table_of_colors_is_checked_before_it_goes_in(
    qtbot, window, new_requests, prompts, tmp_path
):
    inspector, _view = clip_on_timeline(qtbot, window, new_requests, prompts, tmp_path)
    lut = inspector.effects.rows[EffectKind.LUT]
    bad, good = tmp_path / "ruim.cube", tmp_path / "boa.cube"
    bad.write_text("LUT_3D_SIZE 2\n", encoding="utf-8")
    good.write_text("LUT_3D_SIZE 2\n" + rows(2), encoding="utf-8")
    for answer in ([], [bad]):  # cancelou; arquivo que não serve
        prompts.media_paths = [answer]
        lut.check.click()
        assert effects(window) == () and not lut.check.isChecked()
    assert "ruim.cube" in prompts.errors[-1][1]
    prompts.media_paths = [[good]]
    lut.check.click()
    assert (effects(window)[0].file, effects(window)[0].amount.base) == (good, 100)
    assert lut.file_label.text() == "boa.cube"
