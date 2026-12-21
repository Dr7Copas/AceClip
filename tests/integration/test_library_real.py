"""Efeito do AceClip de verdade: gerado na biblioteca, posto no cursor e exportado no ponto
certo (Etapa 6.3)."""

import pytest
from tests.integration.test_phase5_end_to_end_real import onsets
from tests.integration.test_render_real import binaries, export, make, project_with

from app.application.commands.timeline import AddAudioAtCursor, execute
from app.application.use_cases import LibraryUseCases
from app.domain.project import FrameRate, Resolution
from app.infrastructure.ffmpeg import FFprobeMediaProber
from app.infrastructure.library import JsonLibraryStore

__all__ = ["binaries", "make"]

pytestmark = pytest.mark.integration
AT_FRAME = 60  # 2,0 s a 30 fps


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
