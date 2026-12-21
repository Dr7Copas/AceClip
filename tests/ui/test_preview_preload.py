"""Preview com reserva: o próximo trecho fica aberto num segundo player e os dois trocam no
corte, sem abrir arquivo nem buscar posição na hora."""

import pytest
from tests.ui.test_preview import FakePlayer, Now, make_project, media

from app.ui.preview import PreviewController
from app.ui.preview.controller import FAILED, TICK_MS
from app.ui.preview.video_lane import VideoLane

pytestmark = pytest.mark.ui


class Slow(FakePlayer):
    ready = True

    def is_ready(self):
        return self.ready


def montage():
    """Cortes de 15 quadros (meio segundo a 30 fps) alternando três arquivos."""
    files = [media(f"{name}.mp4") for name in "abc"]
    return make_project(*((files[k % 3], 15 * k, 15) for k in range(6)))


@pytest.fixture
def lane(qapp):
    first, second, now = Slow(), Slow(), Now()
    pair = VideoLane(first, second)
    controller = PreviewController(pair, now_ms=now)
    controller.set_project(montage())
    controller.refresh()
    yield controller, pair, first, second, now
    controller.clear()


def advance_to(controller, now, frame):
    while controller.frame < frame:
        now.ms += TICK_MS
        controller.tick()


def test_next_cut_is_preloaded_silent_and_paused(lane):
    controller, pair, first, second, _now = lane
    controller.play()
    assert first.named("load") == [("load", "a.mp4")]
    assert second.named("load") == [("load", "b.mp4")]
    assert second.calls[-2:] == [("seek", 0), ("pause",)]
    assert ("volume", 0.0) in second.calls
    assert pair.preloaded is not None
    assert controller._boundary_timer.isActive()  # a troca marcada para o quadro 15


def test_the_cut_swaps_players_without_loading_or_seeking(lane):
    controller, pair, first, second, now = lane
    controller.play()
    seeks = len(second.named("seek"))
    now.ms = 499  # o timer do corte disparou 1 ms antes do relógio chegar ao quadro 15
    controller._on_boundary()
    assert controller.frame == 15
    assert ("load", "b.mp4") not in first.calls  # nada aberto na hora do corte
    assert len(second.named("seek")) == seeks and second.named("play")
    assert second.named("volume")[-1] == ("volume", 1.0)
    # o player antigo pausou e virou a reserva do corte seguinte
    assert first.named("pause") and first.named("load")[-1] == ("load", "c.mp4")
    assert pair.preloaded[0].name == "c.mp4"
    advance_to(controller, now, 16)
    assert controller.frame >= 15  # o relógio não voltou para antes do corte


def test_falls_back_to_loading_when_the_reserve_is_not_ready(lane):
    controller, _pair, first, second, now = lane
    controller.play()
    second.ready = False
    advance_to(controller, now, 15)
    assert ("load", "b.mp4") in first.calls  # como antes: abre no player ativo
    assert not second.named("play")


def test_a_failed_reserve_does_not_cover_the_current_clip(lane):
    controller, pair, _first, second, _now = lane
    shown = []
    controller.message_changed.connect(shown.append)
    controller.play()
    second.error("arquivo corrompido")
    assert FAILED not in shown and pair.preloaded is None


def test_scrubbing_pausing_and_closing_drop_the_reserve(lane):
    controller, pair, first, second, _now = lane
    controller.play()
    controller.set_frame(40)
    assert pair.preloaded is None or pair.preloaded[0].name != "b.mp4"
    controller.pause()
    assert pair.preloaded is None and not controller._boundary_timer.isActive()
    controller.clear()
    assert first.named("unload") and second.named("unload")
