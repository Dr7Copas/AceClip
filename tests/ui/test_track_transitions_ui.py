"""Seção Transição: tipos novos, direção só onde existe, e a mesma transição em todos os
cortes da trilha por botão (um passo de desfazer, com a contagem dos pulados)."""

import pytest
from tests.ui.test_main_window import (
    clip_on_timeline,
    new_requests,
    services,
    settings_choices,
    timeline_clips,
    window,
)

from app.application.commands.timeline import SplitClip
from app.domain.timeline import TrackKind

__all__ = ["new_requests", "services", "settings_choices", "window"]  # fixtures reaproveitadas
pytestmark = pytest.mark.ui


def video_outs(window):
    return [c.transition_out for c in timeline_clips(window) if c.kind is TrackKind.VIDEO]


def cut_into_four(window):
    """Cortes em 900, 1000, 1100 e 1103 (25 fps): o clipe de 3 quadros não comporta 0,5 s."""
    for frame in (900, 1000, 1100, 1103):
        clip = next(
            c for c in timeline_clips(window)
            if c.kind is TrackKind.VIDEO and c.start < frame < c.end
        )  # fmt: skip
        window.workspace.run_timeline(SplitClip(clip.clip_id, frame))


def test_apply_to_every_cut_counts_skips_and_undoes_in_one_step(
    qtbot, window, new_requests, prompts, tmp_path
):
    inspector, view = clip_on_timeline(qtbot, window, new_requests, prompts, tmp_path)
    section = inspector.transition
    cut_into_four(window)
    view.select(timeline_clips(window)[0].clip_id)
    assert not section.apply_all_button.isEnabled()  # sem transição escolhida
    assert section.clear_all_button.isEnabled()

    section.kind.setCurrentIndex(section.kind.findText("Clarão (passa pelo branco)"))
    assert not section.direction.isEnabled()  # clarão não tem direção
    assert section.apply_all_button.isEnabled()
    section.apply_all_button.click()

    outs = video_outs(window)  # o 1º já tinha o clarão ao escolher o tipo
    assert [o.kind if o else None for o in outs] == ["flash", "flash", None, None, None]
    message = window.statusBar().currentMessage()
    assert message.startswith("Transição aplicada em 2 de 4 corte(s)") and "2 sem espaço" in message
    assert window.undo_action.text() == "&Desfazer: transição em todos os cortes"
    window.undo_action.trigger()  # um passo: só o 2º corte volta
    assert [o.kind if o else None for o in video_outs(window)][:2] == ["flash", None]
    window.redo_action.trigger()

    section.kind.setCurrentIndex(section.kind.findText("Deslizar"))
    assert section.direction.isEnabled()
    section.clear_all_button.click()
    assert video_outs(window) == [None] * 5
    assert window.statusBar().currentMessage().startswith("Transições tiradas de 2 corte(s)")
    window.undo_action.trigger()
    assert [o.kind if o else None for o in video_outs(window)][:2] == ["slide", "flash"]


def test_every_kind_is_offered(qtbot, window, new_requests, prompts, tmp_path):
    inspector, _view = clip_on_timeline(qtbot, window, new_requests, prompts, tmp_path)
    kind = inspector.transition_kind
    texts = [kind.itemText(i) for i in range(kind.count())]
    assert len(texts) == 10 and texts[0] == "Nenhuma"
    assert {"Zoom", "Desfoque", "Pixelizar", "Círculo"} <= set(texts)
