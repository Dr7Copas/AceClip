"""Seção "Enquadramento" do inspetor ligada aos comandos (janela de verdade, serviços falsos)."""

from fractions import Fraction

from tests.ui.test_main_window import (
    WAIT_MS,
    audio_clip,
    clip_on_timeline,
    new_requests,
    services,
    settings_choices,
    timeline_clips,
    window,
)

__all__ = ["new_requests", "services", "settings_choices", "window"]  # fixtures reaproveitadas

from app.domain.project import Resolution


def test_framing_sliders_fill_reset_and_the_exact_frame(
    qtbot, window, services, new_requests, prompts, tmp_path
):
    inspector, view = clip_on_timeline(qtbot, window, new_requests, prompts, tmp_path)
    (tmp_path / "a.mp4").write_bytes(b"x")
    panel = window.editor_screen.preview_panel
    framing = inspector.framing
    assert not framing.isHidden()
    focus_x = framing.sliders["focus_x"]

    focus_x.setSliderDown(True)
    focus_x.setValue(300)
    focus_x.setValue(250)
    assert window.undo_action.text() == "&Desfazer: adicionar à timeline"
    focus_x.setSliderDown(False)
    focus_x.sliderReleased.emit()

    clip = timeline_clips(window)[0]
    assert (clip.zoom.base, clip.focus_x.base, clip.focus_y.base) == (100, 250, 500)
    assert window.undo_action.text() == "&Desfazer: ajustar enquadramento"
    assert framing.value_labels["focus_x"].text() == "25%"

    # projeto vertical: "Preencher" calcula o zoom que cobre a tela (16:9 em 9:16)
    window.workspace.document.project.change_resolution(Resolution.VERTICAL_FULL_HD)
    view.select(audio_clip(window).clip_id)
    assert framing.isHidden()  # só para vídeo
    view.select(timeline_clips(window)[0].clip_id)
    framing.fill_button.click()
    assert timeline_clips(window)[0].zoom.base == 317
    assert timeline_clips(window)[0].focus_x.base == 250  # o foco fica
    # pausado, o preview mostra o quadro exato, já enquadrado
    qtbot.waitUntil(lambda: panel.stack.currentWidget() is panel.still_label, timeout=WAIT_MS)
    assert services.engine.stills[-1].video[0].zoom == 317

    framing.reset_button.click()
    assert not timeline_clips(window)[0].framed
    qtbot.waitUntil(lambda: panel.stack.currentWidget() is not panel.still_label, timeout=WAIT_MS)
    window.undo_action.trigger()
    assert timeline_clips(window)[0].zoom.base == 317


def test_framing_keyframes_follow_the_playhead(qtbot, window, new_requests, prompts, tmp_path):
    inspector, view = clip_on_timeline(qtbot, window, new_requests, prompts, tmp_path)  # 25 fps
    framing = inspector.framing
    key = framing.key_buttons["zoom"]
    zoom = framing.sliders["zoom"]

    view.set_playhead(25)
    key.click()  # 1 s, valor atual (100)
    view.set_playhead(75)
    key.click()  # 3 s
    zoom.setValue(300)  # editar com animação: muda o keyframe no cursor

    values = timeline_clips(window)[0].zoom
    assert [(k.time, k.value) for k in values.keyframes] == [
        (Fraction(1), 100),
        (Fraction(3), 300),
    ]
    assert window.undo_action.text() == "&Desfazer: ajustar keyframe"
    view.set_playhead(50)
    assert zoom.value() == 200 and not key.isChecked()
    assert not view.grab().isNull()  # losangos do zoom na timeline
    view.set_playhead(5000)  # fora do clipe: animado não se edita
    assert not key.isEnabled() and not zoom.isEnabled()
    assert framing.sliders["focus_x"].isEnabled()  # o que não é animado continua editável
