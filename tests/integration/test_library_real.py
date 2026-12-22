"""Efeito do AceClip de verdade: gerado na biblioteca, posto no cursor e exportado no ponto
certo (Etapa 6.3)."""

import array
import math
import subprocess

import pytest
from tests.integration.test_render_real import binaries, export, make, project_with

from app.application.commands.timeline import AddAudioAtCursor, execute
from app.application.use_cases import LibraryUseCases
from app.domain.project import FrameRate, Resolution
from app.infrastructure.ffmpeg import FFprobeMediaProber
from app.infrastructure.library import JsonLibraryStore

__all__ = ["binaries", "make"]

pytestmark = pytest.mark.integration
AT_FRAME = 60  # 2,0 s a 30 fps
RATE = 48_000


def pcm(binaries, path, filters):
    raw = subprocess.run(
        [str(binaries.ffmpeg), "-v", "error", "-i", str(path), "-vn", "-ac", "1",
         "-af", filters, "-ar", str(RATE), "-f", "s16le", "-"],
        check=True, capture_output=True, timeout=120,
    ).stdout  # fmt: skip
    return array.array("h", raw)


def envelope(samples, window):
    return [
        math.sqrt(sum(v * v for v in samples[i : i + window]) / window)
        for i in range(0, len(samples) - window, window)
    ]


def onsets(binaries, path):
    """Inícios dos sons graves no áudio exportado, em segundos."""
    window = RATE // 200  # 5 ms
    levels = envelope(pcm(binaries, path, "lowpass=f=150,lowpass=f=150"), window)
    threshold = max(levels) / 2
    found, last = [], -1.0
    for index in range(1, len(levels)):
        moment = index * window / RATE
        if levels[index - 1] < threshold <= levels[index] and moment - last > 0.2:
            found.append(moment)
            last = moment
    return found


def test_aceclip_impact_lands_on_its_frame_in_the_export(binaries, make, tmp_path):
    video = make("silencio.mp4",
                 "-f", "lavfi", "-i", "testsrc2=s=320x180:r=30:d=4",
                 "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
                 "-t", "4", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac")  # fmt: skip
    project = project_with(binaries, [(video, None)], rate=FrameRate(30),
                           resolution=Resolution(320, 180))  # fmt: skip
    library = LibraryUseCases(JsonLibraryStore(tmp_path / "biblioteca"))
    impact = next(i for i in library.items() if i.item_id == "aceclip-impacto")
    source = FFprobeMediaProber(binaries.ffprobe).probe(library.file_for(impact))
    assert source.info.video is None and source.info.audio
    project.add_media(source)
    execute(project, AddAudioAtCursor(source.media_id, AT_FRAME))
    output = export(binaries, project, tmp_path / "com_efeito.mp4")
    found = onsets(binaries, output)
    # o primeiro início é o do efeito (o grave que decai ainda passa do limiar depois)
    assert found and abs(found[0] - AT_FRAME / 30) <= 0.010, found
