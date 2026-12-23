"""Transparência lida de arquivos de verdade (9.16)."""

import pytest
from tests.integration.test_render_real import binaries, make

from app.application.use_cases import LibraryUseCases
from app.application.use_cases.library_folder import read_folder
from app.infrastructure.ffmpeg import FFprobeMediaProber
from app.infrastructure.library import JsonLibraryStore

__all__ = ["binaries", "make"]
pytestmark = pytest.mark.integration
SOLID = ["-f", "lavfi", "-i", "testsrc2=s=64x48:r=10:d=1"]
CLEAR = ["-f", "lavfi", "-i", "color=red@0.5:s=64x48:r=10:d=1,format=rgba"]
ONE = ["-frames:v", "1"]
VP9 = ["-c:v", "libvpx-vp9", "-deadline", "realtime"]


def test_alpha_and_facts_of_each_format(binaries, make, tmp_path):
    root = tmp_path / "pacote"
    root.mkdir()
    palette = ["-vf", "split[a][b];[a]palettegen=reserve_transparent=1[p];[b][p]paletteuse"]
    expected = {
        "opaca.png": (SOLID, [*ONE, "-pix_fmt", "rgb24"], False),
        "clara.png": (CLEAR, [*ONE, "-pix_fmt", "rgba"], True),
        "opaca.jpg": (SOLID, ONE, False),
        "perdas.webp": (SOLID, [*ONE, "-c:v", "libwebp", "-pix_fmt", "yuv420p"], False),
        "perdas_clara.webp": (CLEAR, [*ONE, "-c:v", "libwebp", "-pix_fmt", "yuva420p"], True),
        "sem_perdas.webp": (SOLID, [*ONE, "-c:v", "libwebp", "-lossless", "1"], False),
        "sem_perdas_clara.webp": (CLEAR, [*ONE, "-c:v", "libwebp", "-lossless", "1"], True),
        "opaco.webm": (SOLID, [*VP9, "-pix_fmt", "yuv420p"], False),
        "claro.webm": (CLEAR, [*VP9, "-pix_fmt", "yuva420p"], True),
        "claro.mov": (CLEAR, ["-c:v", "prores_ks", "-profile:v", "4444", "-pix_fmt",
                              "yuva444p10le"], True),
        "opaco.mp4": (SOLID, ["-pix_fmt", "yuv420p"], False),
        "paleta.png": (CLEAR, [*palette, *ONE], None),
    }  # fmt: skip
    for name, (source, options, _alpha) in expected.items():
        make(f"pacote/{name}", *source, *options)
    make("pacote/som.wav", "-f", "lavfi", "-i", "sine=d=1.5")
    before = {p.name: (p.stat().st_size, p.stat().st_mtime_ns) for p in root.iterdir()}

    library = LibraryUseCases(
        JsonLibraryStore(tmp_path / "dados"), prober=FFprobeMediaProber(binaries.ffprobe)
    )
    contents = read_folder(root, library)
    assert contents.failures == () and len(contents.found) == len(expected) + 1
    facts = {a.path.name: a.facts for a in contents.found}
    for name, (_source, _options, alpha) in expected.items():
        assert (facts[name].width, facts[name].height) == (64, 48), name
        if alpha is not None:
            assert facts[name].has_alpha is alpha, name
        else:
            assert facts[name].has_alpha == (b"tRNS" in (root / name).read_bytes()), name
    assert facts["som.wav"].duration == 1.5 and facts["opaca.png"].duration == 0
    assert facts["claro.webm"].duration == pytest.approx(1, abs=0.15)
    assert before == {p.name: (p.stat().st_size, p.stat().st_mtime_ns) for p in root.iterdir()}
