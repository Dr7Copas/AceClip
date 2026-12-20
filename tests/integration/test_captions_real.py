"""Legendas geradas pelo Whisper real caem no tempo certo da timeline (clipe cortado e movido).

Fala sintética do Windows com texto inventado. Pulado sem FFmpeg, modelo ou voz pt-BR.
"""

import itertools
import os
import subprocess
from fractions import Fraction

import pytest
from tests.integration.test_transcription_real import binaries, sound_onsets, speech

from app.application.commands.timeline import AddMediaToTimeline, execute
from app.application.use_cases import CaptionGenerator, HighlightFinder, caption_requests
from app.core.bootstrap import model_manager
from app.domain.captions import captions_on_timeline
from app.domain.highlights import normalize_text
from app.domain.models import WHISPER_TURBO
from app.domain.project import AceClipProject, FrameRate
from app.infrastructure.ffmpeg import FFmpegTranscriber, FFprobeMediaProber
from app.infrastructure.filesystem import paths_under

__all__ = ["binaries"]

FALA = "Atenção, pessoal. A ponte caiu e agora precisamos achar outro caminho até o castelo."


def test_captions_land_where_the_speech_is_on_the_timeline(binaries, tmp_path):
    model = model_manager(os.environ, paths_under(tmp_path / "home")).path(WHISPER_TURBO)
    if model is None:
        pytest.skip("modelo do Whisper não instalado")
    wav = speech(tmp_path, FALA)
    media = tmp_path / "gravação.m4a"
    subprocess.run([str(binaries.ffmpeg), "-v", "error", "-y", "-f", "lavfi", "-i",
                    "anullsrc=r=48000:cl=stereo:d=5", "-i", str(wav), "-filter_complex",
                    "[0][1]concat=n=2:v=0:a=1,apad=pad_dur=3", "-c:a", "aac", str(media)],
                   check=True, capture_output=True, timeout=60)  # fmt: skip
    onset = 5 + sound_onsets(binaries, wav)[0]
    source = FFprobeMediaProber(binaries.ffprobe).probe(media)
    project = AceClipProject.create("Legendas", FrameRate.FPS_30)
    project.add_media(source)
    # o clipe começa aos 3 s da gravação e fica aos 2 s (60 quadros) da timeline
    execute(project, AddMediaToTimeline(source.media_id, start=60, source_in=Fraction(3)))

    finder = HighlightFinder(FFmpegTranscriber(binaries.ffmpeg, model, tmp_path / "cache"))
    captions = CaptionGenerator(finder).generate(caption_requests(project))
    project.replace_captions({source.media_id}, captions)
    placed = captions_on_timeline(project.timeline, project.captions, project.frame_rate)

    text = normalize_text(" ".join(p.caption.text for p in placed))
    assert "ponte" in text and "castelo" in text, text
    assert all(len(p.caption.text) <= 32 for p in placed)
    expected = 60 + (onset - 3) * 30
    assert abs(placed[0].start - expected) <= 18, (placed[0].start, expected)  # 0,6 s
    assert all(a.end <= b.start for a, b in itertools.pairwise(placed))
    assert all(p.words for p in placed)  # tempo por palavra, para a 4.9
