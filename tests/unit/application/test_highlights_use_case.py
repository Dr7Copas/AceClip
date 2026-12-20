from fractions import Fraction
from pathlib import Path

import pytest

from app.application.use_cases import HighlightFinder
from app.domain.highlights import AnalysisError, HighlightParams, MediaSignals
from app.domain.media import AudioStreamInfo, MediaFingerprint, MediaInfo, MediaSource, new_media_id


class FakeAnalyzer:
    def __init__(self):
        self.calls = []

    def analyze(self, source, on_progress=lambda f: None, check_cancelled=None):
        self.calls.append(source)
        on_progress(1.0)
        values = tuple(-20.0 if 1000 <= i < 1030 else -40.0 for i in range(3000))
        return MediaSignals(300, 0.1, values)


def media():
    info = MediaInfo(Fraction(300), None, (AudioStreamInfo(0, "aac", 48000, 2),))
    return MediaSource(new_media_id(), Path(r"C:\m\a.mp4"), MediaFingerprint(1, 1), info)


def test_finds_highlights_through_the_analyzer():
    analyzer, progress = FakeAnalyzer(), []
    finder = HighlightFinder(analyzer)

    (found,) = finder.find(media(), on_progress=progress.append)

    assert finder.available and progress == [1.0]
    assert float(found.peak) == 101.5
    assert finder.find(media(), HighlightParams(min_excitement=30)) == ()


def test_unavailable_without_ffmpeg_and_cancel_after_measuring():
    finder = HighlightFinder(None, "Análise desabilitada: sem FFmpeg")
    assert not finder.available
    with pytest.raises(AnalysisError, match="sem FFmpeg"):
        finder.find(media())

    class Cancelled(Exception):
        pass

    def cancel():
        raise Cancelled

    with pytest.raises(Cancelled):
        HighlightFinder(FakeAnalyzer()).find(media(), check_cancelled=cancel)


def test_locate_follows_speed_and_skips_other_media(prober):
    from fractions import Fraction
    from pathlib import Path as P

    from app.application.commands.timeline import AddMediaToTimeline, SetSpeed
    from app.application.use_cases import (
        MediaImporter,
        ProjectUseCases,
        Workspace,
        locate_in_timeline,
    )  # fmt: skip
    from app.domain.project import FrameRate, Resolution
    from app.infrastructure.project_files import JsonProjectRepository

    class Prompts:
        def show_error(self, *a):
            raise AssertionError(a)

    ws = Workspace(ProjectUseCases(JsonProjectRepository()), Prompts())
    ws.new_project("P", FrameRate.PAL_25, Resolution.HD_720)
    ws.add_media(ws.document, MediaImporter(prober).read([P("C:/a.mp4"), P("C:/b.mp4")]).sources)
    a, b = (m.media_id for m in ws.document.project.media)
    ws.run_timeline(AddMediaToTimeline(b, duration=250))
    ws.run_timeline(AddMediaToTimeline(a, source_in=Fraction(20), duration=250))
    project = ws.document.project
    clip_a = next(c for c in project.timeline.tracks[0].clips if c.media_id == a)
    assert locate_in_timeline(project, a, Fraction(24)) == (clip_a.clip_id, 250 + 100)
    assert locate_in_timeline(project, a, Fraction(31)) is None  # depois do trecho
    assert locate_in_timeline(project, a, Fraction(5)) is None  # antes
    ws.run_timeline(SetSpeed(clip_a.clip_id, Fraction(2)))
    project = ws.document.project
    clip_a = next(c for c in project.timeline.tracks[0].clips if c.media_id == a)
    assert locate_in_timeline(project, a, Fraction(24)) == (clip_a.clip_id, 250 + 50)
