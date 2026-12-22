from datetime import UTC, datetime
from fractions import Fraction
from pathlib import Path

import pytest

from app.application.commands.timeline import AddMediaToTimeline, execute
from app.application.use_cases import ExportService, build_render_plan
from app.domain.export.plan import RenderError
from app.domain.media import (
    AudioStreamInfo,
    MediaFingerprint,
    MediaInfo,
    MediaSource,
    VideoStreamInfo,
    new_media_id,
)
from app.domain.project import AceClipProject, FrameRate, Resolution
from app.domain.timeline import Timeline, Track, TrackKind, new_id

NTSC = FrameRate.NTSC_29_97


def media(path, *, video=True, audio=1):
    return MediaSource(
        new_media_id(),
        Path(path),
        MediaFingerprint(1, 1),
        MediaInfo(
            Fraction(10),
            VideoStreamInfo(0, "hevc", 1920, 1080) if video else None,
            tuple(AudioStreamInfo(i + 1, "aac", 48000, 2) for i in range(audio)),
        ),
    )


def project(*sources):
    result = AceClipProject.create(
        "P",
        frame_rate=NTSC,
        resolution=Resolution.VERTICAL_FULL_HD,
        clock=lambda: datetime(2026, 12, 14, tzinfo=UTC),
    )
    for source in sources:
        result.add_media(source)
    return result


def add(target, source, **kwargs):
    execute(target, AddMediaToTimeline(source.media_id, **kwargs))


def test_plan_has_gaps_and_exact_source_times():
    source = media(r"C:\m\a.mp4", audio=2)
    target = project(source)
    add(target, source, start=30, duration=60, source_in=Fraction(2))

    plan = build_render_plan(target)

    assert (plan.width, plan.height, plan.total_frames) == (1080, 1920, 90)
    gap, clip = plan.video
    assert (gap.media, gap.frames) == (None, 30)
    assert (clip.frames, clip.source_start) == (60, 2)
    assert [(p.stream_index, p.timeline_start) for p in plan.audio] == [
        (1, Fraction(30 * 1001, 30000)),
        (2, Fraction(30 * 1001, 30000)),
    ]
    assert plan.audio[0].duration == Fraction(60 * 1001, 30000)


def test_upper_video_track_wins_and_lower_clip_resumes_at_the_right_instant():
    bottom, top = media(r"C:\m\b.mp4"), media(r"C:\m\t.mp4", audio=0)
    target = project(bottom, top)
    add(target, bottom, duration=90)
    extra = Track(new_id(), TrackKind.VIDEO)
    target.set_timeline(Timeline((*target.timeline.tracks, extra)))
    add(target, top, start=100, duration=20)
    top_clip = next(c for c in target.timeline.clips() if c.start == 100)
    from app.application.commands.timeline import MoveClip

    execute(target, MoveClip(top_clip.clip_id, 30, extra.track_id))

    plan = build_render_plan(target)

    assert [(s.media, s.frames) for s in plan.video] == [(bottom, 30), (top, 20), (bottom, 40)]
    assert plan.video[2].source_start == Fraction(50 * 1001, 30000)
    assert sum(segment.frames for segment in plan.video) == plan.total_frames
    assert len(plan.media_sources()) == 2


def test_empty_timeline_is_refused():
    with pytest.raises(RenderError, match="vazia"):
        build_render_plan(project())


# --- caso de uso ---------------------------------------------------------------------


class FakeEngine:
    def __init__(self):
        self.calls = []

    def render(self, plan, output, on_progress, check_cancelled):
        self.calls.append((plan, output))


@pytest.fixture
def ready(tmp_path):
    path = tmp_path / "a.mp4"
    path.write_bytes(b"x")
    source = media(path)
    target = project(source)
    add(target, source, duration=30)
    return target, path


def test_prepare_adds_extension_and_run_calls_engine(ready, tmp_path):
    target, _ = ready
    engine = FakeEngine()
    service = ExportService(engine)

    plan, output = service.prepare(target, tmp_path / "final")

    assert output == tmp_path / "final.mp4"
    assert service.run(plan, output).path == output
    assert engine.calls == [(plan, output)]


def test_refuses_to_overwrite_an_original_in_any_case(ready):
    target, path = ready
    with pytest.raises(RenderError, match="originais"):
        ExportService(FakeEngine()).prepare(target, Path(str(path).upper()))


def test_run_refuses_missing_media_and_folder(ready, tmp_path):
    target, path = ready
    service = ExportService(FakeEngine())
    plan, output = service.prepare(target, tmp_path / "nao" / "x.mp4")
    with pytest.raises(RenderError, match="pasta"):
        service.run(plan, output)

    path.unlink()
    plan, output = service.prepare(target, tmp_path / "x.mp4")
    with pytest.raises(RenderError, match=r"a\.mp4"):
        service.run(plan, output)


def test_unavailable(ready, tmp_path):
    service = ExportService(None, "Exportação desabilitada: sem FFmpeg")
    assert not service.available
    with pytest.raises(RenderError, match="sem FFmpeg"):
        service.prepare(ready[0], tmp_path / "x.mp4")
