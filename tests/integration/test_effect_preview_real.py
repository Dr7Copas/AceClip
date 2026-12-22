"""Trechos do preview com efeitos: iguais à exportação, quadro a quadro, e tocando de verdade
por cima do original, em sincronia."""

import subprocess
import time
from fractions import Fraction
from itertools import pairwise

import pytest
from tests.integration.test_render_real import binaries, lavfi, make, project_with

from app.application.commands.timeline import (
    AddMediaToTimeline,
    SetAnimation,
    SetColor,
    SetFades,
    SetSpeed,
    SetTransition,
    execute,
)
from app.application.task_manager import TaskManager
from app.application.use_cases import ExportService
from app.application.use_cases.effect_preview import chunk_plan, effect_chunks
from app.core.bootstrap import fonts_folder
from app.domain.overlays import Overlay, OverlayKind, new_overlay_id
from app.domain.project import FrameRate, Resolution
from app.domain.timeline import (
    AnimatedValue,
    Keyframe,
    TrackKind,
    Transition,
    TransitionKind,
)
from app.infrastructure.ffmpeg import FFmpegRenderer, FFprobeMediaProber
from app.infrastructure.ffmpeg.preview_render import TAIL_FRAMES, prune
from app.ui.preview import PreviewController, QtPreviewPlayer
from app.ui.preview.effect_preparer import EffectPreparer
from app.ui.preview.effects import EffectPlayback, PreviewStack
from app.ui.preview.video_lane import VideoLane
from app.ui.tasks import TaskRunner

__all__ = ["binaries", "make"]
pytestmark = [pytest.mark.integration, pytest.mark.ui]
SMALL = (96, 54)


def gray(binaries, path):
    """Os quadros do vídeo, pequenos e em cinza."""
    raw = subprocess.run(
        [str(binaries.ffmpeg), "-v", "error", "-i", str(path), "-vf",
         f"scale={SMALL[0]}:{SMALL[1]}:flags=area,format=gray", "-fps_mode", "passthrough",
         "-f", "rawvideo", "-"],
        check=True, capture_output=True, timeout=60,
    ).stdout  # fmt: skip
    size = SMALL[0] * SMALL[1]
    return [raw[i : i + size] for i in range(0, len(raw), size)]


def difference(a, b):
    return sum(abs(x - y) for x, y in zip(a, b, strict=True)) / len(a)


def moving(make, name, seconds, *extra, rate=30):
    return make(
        name, *lavfi(f"testsrc2=s=1280x720:r={rate}:d={seconds}"), *lavfi(f"sine=d={seconds}"),
        *extra, "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p", "-c:a", "aac",
    )  # fmt: skip


def videos(project):
    return next(t for t in project.timeline.tracks if t.kind is TrackKind.VIDEO).clips


@pytest.mark.parametrize("rate", [FrameRate.FPS_30, FrameRate.NTSC_29_97])
def test_every_frame_matches_the_export(binaries, make, tmp_path, rate):
    first = moving(make, "a.mp4", 12)
    vfr = moving(
        make, "vfr.mp4", 12, "-vf", r"select='not(mod(n\,7))+not(mod(n\,2))'",
        "-fps_mode", "vfr", rate=60,
    )  # fmt: skip
    project = project_with(binaries, [(first, 200)], rate=rate, resolution=Resolution.HD_720)
    second = FFprobeMediaProber(binaries.ffprobe).probe(vfr)
    project.add_media(second)
    execute(
        project,
        AddMediaToTimeline(second.media_id, start=200, source_in=Fraction(1), duration=200),
    )
    left, right = (clip.clip_id for clip in videos(project))
    execute(project, SetSpeed(right, Fraction(5, 4)))
    execute(project, SetColor(left, 10, 20, 20))
    execute(project, SetFades(left, 150, 0))  # atravessa a divisa dos primeiros trechos
    zoom = AnimatedValue(100, (Keyframe(Fraction(2), 100), Keyframe(Fraction(6), 180)))
    execute(project, SetAnimation(right, "zoom", zoom))
    execute(project, SetTransition(left, Transition(TransitionKind.SLIDE, 20)))
    overlay = Overlay(new_overlay_id(), OverlayKind.TEXT, 30, 260, text="Olá")
    project.set_overlays((overlay,))
    renderer = FFmpegRenderer(binaries.ffmpeg, fonts=fonts_folder())
    output = tmp_path / "saida.mp4"
    service = ExportService(renderer)
    plan, output = service.prepare(project, output)
    service.run(plan, output)
    exported = gray(binaries, output)

    chunks = effect_chunks(project)

    assert len(chunks) >= 3
    assert all(a.end == b.start for a, b in pairwise(chunks))
    assert (chunks[0].start, chunks[-1].end) == (0, project.timeline.duration)
    for chunk in chunks:
        path = renderer.render_preview(chunk_plan(project, chunk), tmp_path / "efeitos")
        frames = gray(binaries, path)
        length = chunk.end - chunk.start
        assert len(frames) == length + TAIL_FRAMES
        errors = [difference(frames[n], exported[chunk.start + n]) for n in range(length)]
        shifted = [difference(frames[n], exported[chunk.start + n + 1]) for n in range(length - 1)]
        # e não é o quadro vizinho: o deslocado erra mais
        assert sum(shifted) / len(shifted) > 1.3 * sum(errors) / len(errors)
        # num vídeo de taxa variável, um trecho que começa no meio do clipe conta os tempos
        # do seu primeiro quadro: a diferença chega a um intervalo entre quadros da gravação
        if chunk.start < 210:
            assert max(errors) < 4, (chunk.start, errors.index(max(errors)), max(errors))
        # segunda vez: do cache
        assert renderer.render_preview(chunk_plan(project, chunk), tmp_path / "efeitos") == path


def test_the_cache_has_its_own_limit(tmp_path):
    import os

    for number in range(4):
        path = tmp_path / f"{number}.mp4"
        path.write_bytes(b"x" * 100)
        os.utime(path, (1000 + number, 1000 + number))
    prune(tmp_path, 250)
    assert sorted(p.name for p in tmp_path.iterdir()) == ["2.mp4", "3.mp4"]


def test_playing_shows_the_effects_in_sync_and_releases_the_files(qtbot, binaries, make, tmp_path):
    source = moving(make, "a.mp4", 9)
    project = project_with(
        binaries, [(source, 240)], rate=FrameRate.FPS_30, resolution=Resolution.HD_720
    )
    execute(project, SetColor(videos(project)[0].clip_id, 0, 20, 0))
    tasks = TaskManager(max_workers=1)
    main = VideoLane(QtPreviewPlayer(), QtPreviewPlayer())
    lane = VideoLane(QtPreviewPlayer(), QtPreviewPlayer())
    stack = PreviewStack(main.video_widget(), lane.video_widget())
    qtbot.addWidget(stack)
    stack.resize(320, 180)
    stack.show()
    controller = PreviewController(main)
    folder = tmp_path / "efeitos"
    export_service = ExportService(FFmpegRenderer(binaries.ffmpeg, fonts=fonts_folder()))
    preparer = EffectPreparer(export_service, TaskRunner(tasks), folder)
    playback = EffectPlayback(lane, preparer, controller.picture_offset_ms)
    controller.state_changed.connect(playback.update)
    changes = []
    playback.showing_changed.connect(
        lambda shown: (stack.show_effects(shown), changes.append((controller.frame, shown)))
    )
    try:
        controller.set_project(project)
        qtbot.waitUntil(lambda: len(preparer._paths) == len(preparer.chunks) == 2, timeout=30_000)
        qtbot.wait(500)
        controller.play()
        lags, began = [], time.perf_counter()
        while time.perf_counter() - began < 6:
            qtbot.wait(5)
            if stack.showing_effects and controller.frame > 10:
                shown = lane._active.video_widget().videoSink().videoFrame().startTime() / 1000
                original = main._active.video_widget().videoSink().videoFrame().startTime() / 1000
                lags.append(shown + playback._active[1] * 1000 / 30 - original)
        assert changes == [(0, True)]  # desde o primeiro quadro, sem voltar ao original
        lags.sort()
        assert abs(lags[len(lags) // 2]) < 70, lags[len(lags) // 2]
        controller.set_frame(30)  # pulo com o vídeo tocando
        qtbot.waitUntil(lambda: playback.showing and controller.frame > 40, timeout=3000)
        controller.clear()
        assert not playback.showing
        for path in folder.iterdir():
            path.unlink()  # os players soltaram os arquivos
    finally:
        controller.clear()
        tasks.shutdown(wait=True, timeout=10)
