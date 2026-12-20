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
