"""Preview com dois players: o vídeo e um áudio extra (música embaixo), no mesmo relógio."""

import pytest
from tests.ui.test_preview import FakePlayer, Now, make_project, media

from app.application.commands.timeline import (
    AddAudioAtCursor,
    SetFades,
    SetTrackFlags,
    SplitClip,
    execute,
)
from app.domain.timeline import TrackKind
from app.ui.preview import PreviewController
from app.ui.preview.audio_lane import CORRECTION_COOLDOWN_MS, DRIFT_LIMIT_MS, DRIFT_SAMPLES
from app.ui.preview.controller import AUDIO_ONLY, FAILED, TICK_MS

pytestmark = pytest.mark.ui


def with_music(cuts=0):
    """Vídeo de 300 quadros (30 fps) com música embaixo; ``cuts`` divide o vídeo em pedaços."""
    video, song = media("jogo.mp4"), media("musica.mp3", video=False)
    project = make_project((video, 0, 300))
    project.add_media(song)
    execute(project, AddAudioAtCursor(song.media_id, 0))
    clip = next(c for c in project.timeline.clips() if c.kind is TrackKind.VIDEO)
    for k in range(1, cuts + 1):
        target = next(
            c for c in project.timeline.clips()
            if c.kind is TrackKind.VIDEO and c.start < k * 15 < c.end
        )  # fmt: skip
        execute(project, SplitClip(target.clip_id, k * 15))
    return project, clip, song


@pytest.fixture
def players(qapp):
    main, extra, now = FakePlayer(), FakePlayer(), Now()
    controller = PreviewController(main, now_ms=now, extra_player=extra)
    yield controller, main, extra, now
    controller.clear()


def advance(controller, now, ms):
    for _ in range(ms // TICK_MS):
        now.ms += TICK_MS
        controller.tick()


def test_play_loads_and_starts_both_players(players):
    controller, main, extra, _now = players
    project, _, _ = with_music()
    controller.set_project(project)
    controller.refresh()
    controller.play()
    assert main.named("load") == [("load", "jogo.mp4")]
    assert extra.named("load") == [("load", "musica.mp3")]
    assert extra.named("play") and extra.named("seek")[-1] == ("seek", 0)


def test_video_cuts_do_not_reposition_a_stuck_music_more_than_drift_allows(players):
    """Mesmo com a música parada (posição fixa), os cortes não a reposicionam: só a
    correção de deriva, no máximo uma a cada intervalo."""
    controller, main, extra, now = players
    project, _, _ = with_music(cuts=15)  # um corte a cada meio segundo
    controller.set_project(project)
    controller.play()
    extra_seeks, main_seeks = len(extra.named("seek")), len(main.named("seek"))
    advance(controller, now, 8000)  # passa por 15 cortes; a "música" fica parada em 0 ms
    assert len(main.named("seek")) > main_seeks  # o vídeo é reposicionado nos cortes
    assert len(extra.named("seek")) - extra_seeks <= 3  # só correções de deriva, com intervalo


def test_video_cuts_never_reposition_music_that_follows_the_clock(players):
    """O centro da etapa: numa montagem cortada a cada meio segundo, a música não pula."""
    controller, _main, extra, now = players
    project, _, _ = with_music(cuts=15)
    controller.set_project(project)
    controller.play()
    start = len(extra.named("seek"))

    class Following:
        def __call__(self):
            return now.ms + 20  # dentro do limite

    extra.position = Following()
    advance(controller, now, 8000)
    assert len(extra.named("seek")) == start


def test_sustained_drift_is_corrected_with_cooldown(players):
    controller, _main, extra, now = players
    project, _, _ = with_music()
    controller.set_project(project)
    controller.play()
    start = len(extra.named("seek"))
    extra.position = lambda: now.ms + DRIFT_LIMIT_MS + 100  # adiantada demais
    advance(controller, now, TICK_MS * (DRIFT_SAMPLES + 1))
    assert len(extra.named("seek")) == start  # primeira correção só depois do intervalo
    advance(controller, now, CORRECTION_COOLDOWN_MS)
    assert len(extra.named("seek")) == start + 1
    advance(controller, now, CORRECTION_COOLDOWN_MS // 2)
    assert len(extra.named("seek")) == start + 1


def test_paused_scrub_seeks_both_and_pause_clear_reach_the_music(qtbot, players):
    controller, main, extra, _now = players
    project, _, _ = with_music()
    controller.set_project(project)
    controller.set_frame(60)
    qtbot.waitUntil(lambda: ("seek", 2000) in extra.calls, timeout=2000)
    assert ("seek", 2000) in main.calls
    controller.play()
    controller.pause()
    assert extra.calls[-1] == ("pause",)
    controller.clear()
    assert ("unload",) in extra.calls


def test_music_volume_fades_and_mute_reach_the_second_player(players):
    controller, _main, extra, _now = players
    project, _, song = with_music()
    music = next(c for c in project.timeline.clips() if c.media_id == song.media_id)
    execute(project, SetFades(music.clip_id, 30, 0))
    controller.set_project(project)
    controller.set_frame(15)
    controller.refresh()
    assert extra.named("volume")[-1] == ("volume", 0.5)
    track = next(
        t for t in project.timeline.tracks if any(c.media_id == song.media_id for c in t.clips)
    )
    execute(project, SetTrackFlags(track.track_id, muted=True))
    controller.set_project(project)
    controller.refresh()
    assert extra.calls[-1] == ("pause",)


def test_error_on_the_music_does_not_cover_the_picture(players):
    controller, _main, extra, _now = players
    project, _, _ = with_music()
    messages = []
    controller.message_changed.connect(messages.append)
    controller.set_project(project)
    controller.refresh()
    extra.error("codec")
    controller.set_frame(30)
    controller.refresh()
    assert FAILED not in messages and messages[-1] is None
    assert extra.named("load") == [("load", "musica.mp3")]  # não tenta de novo


def gapped_music(video_spans, music_frames=300):
    video, song = media("jogo.mp4"), media("musica.mp3", video=False)
    project = make_project(*((video, start, length) for start, length in video_spans))
    project.add_media(song)
    execute(project, AddAudioAtCursor(song.media_id, 0))
    return project


@pytest.mark.parametrize(
    "spans",
    [[(0, 100), (130, 170)], [(0, 150)]],
    ids=["buraco-no-video", "musica-depois-do-video"],
)
def test_music_keeps_its_player_through_video_gaps(players, spans):
    controller, main, extra, now = players
    project = gapped_music(spans)
    controller.set_project(project)
    controller.play()
    start = len(extra.named("seek"))
    extra.position = lambda: now.ms + 10  # acompanha o relógio
    messages = []
    controller.message_changed.connect(messages.append)
    advance(controller, now, 9000)
    assert main.named("load") == [("load", "jogo.mp4")]
    assert extra.named("load") == [("load", "musica.mp3")]
    assert len(extra.named("seek")) == start
    assert AUDIO_ONLY in messages  # no trecho sem vídeo


def test_music_loaded_late_is_corrected_without_waiting_the_cooldown(players):
    controller, _, extra, now = players
    project, _, _ = with_music()
    extra.is_ready = lambda: False  # o arquivo ainda abre quando começa a tocar
    controller.set_project(project)
    controller.play()
    start = len(extra.named("seek"))
    extra.is_ready = lambda: True
    extra.position = lambda: now.ms - 400  # a posição antiga foi aplicada atrasada
    advance(controller, now, TICK_MS * (DRIFT_SAMPLES + 2))
    assert len(extra.named("seek")) == start + 1
