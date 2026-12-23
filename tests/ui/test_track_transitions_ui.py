"""Seção Transição: tipos novos, direção só onde existe, e a mesma transição em todos os
cortes da trilha por botão (um passo de desfazer, com a contagem dos pulados)."""

import threading
from dataclasses import replace

import pytest
from tests.ui.test_main_window import (
    clip_on_timeline,
    new_requests,
    services,
    settings_choices,
    timeline_clips,
    window,
)

from app.application.commands.timeline import SetTransition, SplitClip
from app.domain.timeline import Direction, TrackKind, Transition, TransitionKind

__all__ = ["new_requests", "services", "settings_choices", "window"]  # fixtures reaproveitadas
KINDS = len(TransitionKind)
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
    assert len(texts) == KINDS + 1 and texts[0] == "Nenhuma"
    assert {"Zoom", "Desfoque", "Pixelizar", "Círculo", "Chicote", "Giro", "Luz"} <= set(texts)


def select(section, text):
    section.kind.setCurrentIndex(section.kind.findText(text))


def test_spin_offers_two_ways_and_the_others_four_sides(
    qtbot, window, new_requests, prompts, tmp_path
):
    inspector, view = clip_on_timeline(qtbot, window, new_requests, prompts, tmp_path)
    section = inspector.transition
    cut_into_four(window)
    view.select(timeline_clips(window)[0].clip_id)
    select(section, "Chicote")
    section.direction.setCurrentIndex(section.direction.findText("Para baixo"))
    assert video_outs(window)[0].direction is Direction.DOWN
    select(section, "Giro")
    assert [section.direction.itemText(i) for i in range(section.direction.count())] == [
        "Anti-horário", "Horário",
    ]  # fmt: skip
    # baixo e horário são o mesmo giro
    assert video_outs(window)[0] == replace(
        video_outs(window)[0], kind=TransitionKind.SPIN, direction=Direction.RIGHT
    )
    select(section, "Limpar")
    assert section.direction.count() == 4
    assert video_outs(window)[0].direction is Direction.RIGHT


def test_samples_show_every_kind_and_only_apply_when_asked(
    qtbot, window, services, new_requests, prompts, tmp_path
):
    inspector, view = clip_on_timeline(qtbot, window, new_requests, prompts, tmp_path)
    section, samples = inspector.transition, window.transition_samples
    assert not section.samples_button.isEnabled()  # nada encostado depois do clipe
    cut_into_four(window)
    view.select(timeline_clips(window)[0].clip_id)
    before = window.workspace.document.project.state()
    section.samples_button.click()
    gallery = samples.gallery
    qtbot.waitUntil(lambda: len(gallery._frames) == KINDS, timeout=10_000)
    assert gallery.status_label.text() == "" and not gallery.use_button.isEnabled()
    assert {plan.video[0].kind for plan in services.engine.strips} == set(TransitionKind)
    gallery.advance()
    gallery.buttons[TransitionKind.WHIP].click()
    gallery.direction_combo.setCurrentIndex(gallery.direction_combo.findText("Para cima"))
    qtbot.waitUntil(lambda: len(gallery._frames) == KINDS, timeout=10_000)
    redone = [p.video[0] for p in services.engine.strips[KINDS:]]
    assert {s.kind for s in redone} == {k for k in TransitionKind if k.directional}
    assert {s.direction for s in redone} == {"up"}
    assert window.workspace.document.project.state() == before  # marcar não muda nada

    gallery.everywhere_button.click()

    assert samples.gallery is None
    kinds = [(o.kind, o.direction) if o else None for o in video_outs(window)]
    assert kinds == [(TransitionKind.WHIP, Direction.UP)] * 2 + [None] * 3
    assert "2 sem espaço" in window.statusBar().currentMessage()
    window.undo_action.trigger()
    assert window.workspace.document.project.state() == before


def test_using_a_sample_changes_only_this_cut_and_closing_stops_the_work(
    qtbot, window, services, new_requests, prompts, tmp_path
):
    inspector, view = clip_on_timeline(qtbot, window, new_requests, prompts, tmp_path)
    cut_into_four(window)
    view.select(timeline_clips(window)[0].clip_id)
    services.engine.gate = gate = threading.Event()
    inspector.transition.samples_button.click()
    gallery = window.transition_samples.gallery
    gallery.buttons[TransitionKind.GLITCH].click()
    gallery.use_button.click()
    gate.set()
    assert window.transition_samples.gallery is None
    assert [o.kind if o else None for o in video_outs(window)] == ["glitch"] + [None] * 4
    qtbot.wait(100)
    assert len(services.engine.strips) <= 1  # a fila parou


def test_a_failed_sample_is_reported_and_recovers(
    qtbot, window, services, new_requests, prompts, tmp_path
):
    inspector, view = clip_on_timeline(qtbot, window, new_requests, prompts, tmp_path)
    cut_into_four(window)
    view.select(timeline_clips(window)[0].clip_id)
    services.engine.strip_error = "falhou"
    inspector.transition.samples_button.click()
    gallery = window.transition_samples.gallery
    whip, fade = gallery.buttons[TransitionKind.WHIP], gallery.buttons[TransitionKind.FADE]
    qtbot.waitUntil(
        lambda: f"gerar {KINDS} amostra(s)" in gallery.status_label.text(), timeout=10_000
    )
    assert whip.toolTip().endswith("sem amostra") and prompts.errors == []

    services.engine.strip_error = None
    gallery.direction_combo.setCurrentIndex(1)  # refaz as que têm direção
    left = KINDS - sum(kind.directional for kind in TransitionKind)
    qtbot.waitUntil(
        lambda: f"gerar {left} amostra(s)" in gallery.status_label.text(), timeout=10_000
    )
    assert whip.toolTip() == "Chicote" and fade.toolTip().endswith("sem amostra")
    gallery.reject()


def test_selecting_another_clip_shows_its_own_direction(
    qtbot, window, new_requests, prompts, tmp_path
):
    inspector, view = clip_on_timeline(qtbot, window, new_requests, prompts, tmp_path)
    section = inspector.transition
    cut_into_four(window)
    first, second = [c for c in timeline_clips(window) if c.kind is TrackKind.VIDEO][:2]
    for clip, kind, direction in (
        (first, TransitionKind.SPIN, Direction.RIGHT),
        (second, TransitionKind.WHIP, Direction.DOWN),
    ):
        window.workspace.run_timeline(SetTransition(clip.clip_id, Transition(kind, 10, direction)))
    before = window.workspace.document.project.state()
    for clip, kind, direction, sides in (
        (first, "Giro", "Horário", 2),
        (second, "Chicote", "Para baixo", 4),
        (first, "Giro", "Horário", 2),
    ):
        view.select(clip.clip_id)
        assert section.kind.currentText() == kind
        assert (section.direction.currentText(), section.direction.count()) == (direction, sides)
    assert window.workspace.document.project.state() == before
