"""Efeitos com o vídeo tocando: o que entra por cima do original, quando, e o que é preparado."""

from pathlib import Path

import pytest
from PySide6.QtCore import QObject
from PySide6.QtWidgets import QWidget
from tests.ui.test_preview import FakePlayer, make_project, media
from tests.unit.domain.test_timeline import media as full_hd

from app.application.commands.timeline import SetColor, execute
from app.application.use_cases.effect_preview import CHUNK_SECONDS
from app.domain.export.plan import RenderError
from app.domain.overlays import Overlay, OverlayKind, new_overlay_id
from app.ui.preview.controller import MISSING, NOTHING
from app.ui.preview.effect_preparer import PREPARING, EffectPreparer
from app.ui.preview.effects import EffectPlayback, PreviewStack
from app.ui.preview.panel import PreviewPanel
from app.ui.preview.video_lane import VideoLane

pytestmark = pytest.mark.ui
FPS = 30
LONG = CHUNK_SECONDS * FPS


class Player(FakePlayer):
    ready = True

    def is_ready(self):
        return self.ready


class Handle:
    cancelled = False

    def cancel(self):
        self.cancelled = True


class Runner:
    """Guarda as tarefas: o teste diz quando terminam."""

    def __init__(self):
        self.jobs = []

    def run_with_context(self, _name, function, on_success, on_error):
        handle = Handle()
        self.jobs.append((handle, function, on_success, on_error))
        return handle

    def finish(self):
        handle, function, on_success, on_error = self.jobs.pop(0)
        if handle.cancelled:
            return
        try:
            result = function(type("C", (), {"raise_if_cancelled": staticmethod(lambda: None)}))
        except RenderError as error:
            on_error(str(error))
        else:
            on_success(result)

    def finish_all(self):
        while self.jobs:
            self.finish()


class Export:
    available = True
    error = False

    def __init__(self, folder):
        self.folder = folder
        self.plans = []

    def preview(self, plan, _folder, _check):
        if self.error:
            raise RenderError("falhou")
        self.plans.append(plan)
        path = self.folder / f"{len(self.plans)}.mp4"
        path.write_bytes(b"mp4")
        return path


def colored(seconds=10, start=0):
    project = make_project((media("a.mp4"), start, seconds * FPS))
    execute(project, SetColor(next(project.timeline.clips()).clip_id, 0, 30, 0))
    return project


class Rig(QObject):
    suspended = False

    def __init__(self, tmp_path):
        super().__init__()
        self.first, self.second = Player(), Player()
        self.lane = VideoLane(self.first, self.second)
        self.runner, self.export = Runner(), Export(tmp_path)
        self.preparer = EffectPreparer(
            self.export, self.runner, tmp_path, lambda: self.suspended, now=lambda: 0.0
        )
        self.playback = EffectPlayback(self.lane, self.preparer)

    def prepare(self, project, frame=0):
        self.playback.update(project, frame, False)
        self.preparer.pump()
        self.runner.finish_all()


@pytest.fixture
def rig(qapp, tmp_path):
    return Rig(tmp_path)


def test_play_starts_with_the_effects_and_no_wait(rig):
    project = colored()
    rig.prepare(project)
    assert not rig.playback.showing  # parado, quem mostra é o quadro exato
    rig.playback.update(project, 0, True)
    assert rig.playback.showing
    assert all(track == ("track", None) for track in rig.first.named("track"))  # sem som
    assert all(track == ("track", None) for track in rig.second.named("track"))


def test_the_next_chunk_waits_in_reserve_and_takes_over(rig):
    project = colored()
    rig.prepare(project)
    rig.playback.update(project, 0, True)
    seen = []
    rig.playback.showing_changed.connect(seen.append)
    for frame in range(1, 2 * LONG + 3):
        rig.lane._active.current = frame % LONG * 1000 // FPS
        rig.playback.update(project, frame, True)
    assert seen == []  # do primeiro ao terceiro trecho sem voltar ao original
    assert rig.playback._active[1] == 2 * LONG


def test_the_old_chunk_holds_briefly_when_the_next_is_slow_to_open(rig):
    project = colored()
    rig.prepare(project)
    rig.playback.update(project, 0, True)
    rig.lane._active.current = 3000
    rig.playback.update(project, LONG - 30, True)
    rig.lane._standby.ready = False
    rig.playback.update(project, LONG + 2, True)
    assert rig.playback.showing
    rig.playback.update(project, LONG + 20, True)
    assert not rig.playback.showing  # demorou: melhor o original do que uma imagem parada


def test_an_unprepared_chunk_shows_the_original_and_enters_midway_when_ready(rig):
    project = colored()
    rig.playback.update(project, 0, True)
    assert not rig.playback.showing
    rig.prepare(project)
    rig.playback.update(project, 30, True)
    assert not rig.playback.showing  # abre a reserva um pouco à frente
    ((_path, milliseconds),) = {rig.lane.preloaded}
    assert milliseconds == 1300
    rig.playback.update(project, 39, True)
    assert rig.playback.showing


def test_a_late_chunk_is_brought_back_to_the_video(rig):
    project = colored()
    rig.prepare(project)
    rig.playback.update(project, 0, True)
    for frame in range(1, 12):
        rig.lane._active.current = frame * 1000 // FPS - 150
        rig.playback.update(project, frame, True)
    assert rig.lane.preloaded is not None and rig.lane.preloaded[1] > 11 * 1000 // FPS
    assert rig.playback.showing


def test_pausing_and_moving_inside_the_chunk(rig):
    project = colored()
    rig.prepare(project)
    rig.playback.update(project, 0, True)
    rig.playback.update(project, 30, False)
    assert rig.playback.showing  # segura a imagem até o quadro exato chegar
    assert rig.lane._active.calls[-1] == ("seek", 1000)
    rig.playback.update(project, 60, False)
    assert rig.lane._active.calls[-1] == ("seek", 2000)
    rig.playback.update(None, 0, False)
    assert rig.first.named("unload") and rig.second.named("unload")


def test_an_edit_drops_the_picture_at_once_and_undo_brings_it_back(rig):
    project = colored()
    before = project.state()
    rig.prepare(project)
    made = len(rig.export.plans)
    rig.playback.update(project, 0, True)
    execute(project, SetColor(next(project.timeline.clips()).clip_id, 0, -30, 0))
    rig.playback.update(project, 1, True)
    assert not rig.playback.showing
    project.restore(before)
    rig.prepare(project)
    assert len(rig.export.plans) == made  # nada refeito


def test_only_what_is_ahead_is_prepared_and_a_stale_task_is_cancelled(rig):
    source = full_hd(200)
    project = make_project((source, 0, 180 * FPS))
    execute(project, SetColor(next(project.timeline.clips()).clip_id, 0, 30, 0))
    rig.prepare(project, 60 * FPS)
    seconds = sum(p.total_frames for p in rig.export.plans) / FPS
    assert 30 <= seconds <= 30 + 2 * CHUNK_SECONDS
    rig.playback.update(project, 0, False)
    rig.preparer.pump()
    ((handle, *_rest),) = rig.runner.jobs
    rig.playback.update(project, 150 * FPS, False)
    rig.preparer.pump()
    assert handle.cancelled and len(rig.runner.jobs) == 2


def test_playing_skips_what_would_not_be_ready_in_time(rig):
    project = colored()
    rig.playback.update(project, 10, True)
    rig.preparer.pump()
    assert rig.preparer._making.video[0].offset == LONG


def test_play_keeps_the_chunk_almost_ready_and_shows_it_midway(rig):
    project = colored()
    rig.playback.update(project, 30, False)  # editou, com o cursor no meio do trecho
    rig.preparer.pump()
    ((handle, *_rest),) = rig.runner.jobs
    for frame in range(30, 62):  # play antes de ficar pronto; confere a fila ao passar 1 s
        rig.playback.update(project, frame, True)
    assert not handle.cancelled
    rig.runner.finish()
    for frame in range(62, 75):
        rig.playback.update(project, frame, True)
    assert rig.playback.showing


def test_a_chunk_slower_than_estimated_is_still_shown_and_teaches_the_cost(rig):
    project = colored()
    clock = [0.0]
    rig.preparer._now = lambda: clock[0]
    rig.playback.update(project, 10, True)
    rig.preparer.pump()
    making = rig.preparer._making
    assert making.video[0].offset == LONG
    for frame in range(11, LONG + 40):  # o cursor já entrou nele
        rig.playback.update(project, frame, True)
    assert rig.preparer._making is making
    clock[0] = 8.0
    rig.playback.update(project, 2 * LONG - 5, True)  # não sobra o que mostrar
    rig.preparer.pump()
    assert rig.preparer._making is not making
    assert rig.preparer._cost >= 8.0 / CHUNK_SECONDS


def test_pausing_between_two_effects_returns_to_the_sharp_original(rig):
    project = make_project((full_hd(20), 0, 8 * FPS))  # mesma proporção do projeto
    for start in (10, 70):
        overlay = Overlay(new_overlay_id(), OverlayKind.TEXT, start, start + 20, text="oi")
        project.set_overlays((*project.overlays, overlay))
    rig.prepare(project, 10)
    rig.playback.update(project, 10, True)
    assert rig.playback.showing
    rig.playback.update(project, 20, False)
    assert rig.playback.showing  # em cima do texto: o quadro exato vem
    rig.playback.update(project, 20, True)
    rig.playback.update(project, 45, False)
    assert not rig.playback.showing


def test_export_and_the_checkbox_stop_the_preparation(rig):
    project = colored()
    status = []
    rig.preparer.status_changed.connect(status.append)
    rig.playback.update(project, 0, False)
    rig.preparer.pump()
    assert status == [PREPARING]
    rig.suspended = True
    rig.preparer.pump()
    assert rig.runner.jobs[0][0].cancelled and status == [PREPARING, ""]
    rig.suspended = False
    rig.runner.jobs.clear()
    rig.playback.set_enabled(False)
    assert rig.runner.jobs == []
    rig.playback.set_enabled(True)
    rig.runner.finish_all()
    rig.playback.update(project, 0, True)
    assert rig.playback.showing
    rig.playback.set_enabled(False)
    assert not rig.playback.showing


def test_failures_and_lost_files_leave_the_original(rig):
    project = colored(4)
    rig.export.error = True
    rig.prepare(project)
    rig.preparer.pump()
    assert rig.runner.jobs == []  # não insiste
    rig.playback.update(project, 0, True)
    assert not rig.playback.showing
    other = colored(4)
    rig.export.error = False
    rig.prepare(other)
    for path in Path(rig.export.folder).glob("*.mp4"):
        path.unlink()  # cache limpo com o app aberto
    rig.playback.update(other, 5, False)
    rig.playback.update(other, 5, True)
    rig.playback.update(other, 20, True)
    assert rig.preparer._timer.isActive()  # vai refazer


def test_a_chunk_the_player_refuses_is_dropped(rig):
    project = colored()
    rig.prepare(project)
    rig.playback.update(project, 0, True)
    rig.lane._active.error("não abriu")
    assert not rig.playback.showing and rig.preparer.path(0) is None


def test_panel_and_stack(qtbot):
    original, effects = QWidget(), QWidget()
    stack = PreviewStack(original, effects)
    qtbot.addWidget(stack)
    assert not stack.showing_effects
    stack.show_effects(True)
    assert stack.showing_effects
    panel = PreviewPanel()
    qtbot.addWidget(panel)
    panel.set_video_widget(stack)
    panel.show_message(None)
    panel.show_caption("oi")
    assert panel.caption_label.text() == "oi"
    panel.set_effects_showing(True)
    assert panel.caption_label.text() == ""  # já está gravada no trecho
    panel.show_message(NOTHING)  # vazio da timeline com um texto por cima
    assert panel.stack.currentWidget() is stack
    panel.show_message(MISSING)
    assert panel.stack.currentWidget() is panel.message_label
    panel.set_effects_showing(False)
    assert panel.caption_label.text() == "oi"
