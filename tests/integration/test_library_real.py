"""Efeito do AceClip de verdade: gerado na biblioteca, posto no cursor e exportado no ponto
certo (Etapa 6.3)."""

import array
import math
import subprocess

import pytest
from tests.integration.test_render_real import binaries, export, make, project_with

from app.application.commands.timeline import AddAudioAtCursor, execute
from app.application.use_cases import LibraryUseCases
from app.core.bootstrap import library_folder
from app.domain.library import LibraryKind
from app.domain.project import AceClipProject, FrameRate, Resolution
from app.infrastructure.ffmpeg import FFprobeMediaProber
from app.infrastructure.library import JsonLibraryStore, ManifestPacks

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


def test_every_bundled_sound_decodes_and_is_audible(binaries):
    from concurrent.futures import ThreadPoolExecutor

    def peak(item):
        samples = pcm(binaries, item.path, "anull")
        return item.item_id, len(samples) / RATE, max(map(abs, samples), default=0)

    sounds = [i for i in ManifestPacks(library_folder()).items() if i.path.suffix == ".ogg"]
    with ThreadPoolExecutor(6) as pool:
        found = list(pool.map(peak, sounds))
    assert len(found) > 500
    bad = [f for f in found if not (1 / 24 <= f[1] <= 70 and f[2] >= 300)]
    assert bad == []


def test_bundled_explosion_lands_on_its_frame_in_the_export(binaries, make, tmp_path):
    video = make("silencio2.mp4",
                 "-f", "lavfi", "-i", "testsrc2=s=320x180:r=30:d=4",
                 "-f", "lavfi", "-i", "anullsrc=r=48000:cl=stereo",
                 "-t", "4", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac")  # fmt: skip
    project = project_with(binaries, [(video, None)], rate=FrameRate(30),
                           resolution=Resolution(320, 180))  # fmt: skip
    packs = ManifestPacks(library_folder())
    library = LibraryUseCases(JsonLibraryStore(tmp_path / "biblioteca"), packs=packs)
    item = next(i for i in library.items() if i.item_id == "handpress-explosion-01")
    original = pcm(binaries, item.path, "anull")
    loud = max(map(abs, original)) / 4
    offset = next(i for i, v in enumerate(original) if abs(v) >= loud) / RATE
    source = FFprobeMediaProber(binaries.ffprobe).probe(library.file_for(item))
    project.add_media(source)
    execute(project, AddAudioAtCursor(source.media_id, AT_FRAME))
    exported = pcm(binaries, export(binaries, project, tmp_path / "explosao.mp4"), "anull")
    limit = max(map(abs, exported)) / 4
    start = next(i for i, v in enumerate(exported) if abs(v) >= limit) / RATE
    assert abs(start - offset - AT_FRAME / 30) <= 0.010


def test_bundled_fonts_draw_different_captions(binaries, make, tmp_path):
    """Cada fonte da biblioteca chega ao libass: nenhuma cai na fonte padrão."""
    from tests.integration.test_caption_style_real import captioned, still

    from app.domain.captions import CaptionStyle
    from app.domain.library import LibraryKind

    library = LibraryUseCases(
        JsonLibraryStore(tmp_path / "biblioteca"), packs=ManifestPacks(library_folder())
    )
    project = captioned(binaries, make)

    def drawn(name):
        image = still(binaries, project, 30, tmp_path / name)  # viva enquanto se lê
        return bytes(image.constBits())

    drawings = {drawn("anton")}
    fonts = library.items(LibraryKind.FONT)
    for number, item in enumerate(fonts):
        style = CaptionStyle(font=item.name, font_path=library.file_for(item))
        project.set_caption_style(style)
        drawings.add(drawn(f"f{number}"))
    assert len(drawings) == len(fonts) + 1


def test_every_bundled_animation_opens_and_keeps_its_transparency(binaries):
    videos = [i for i in ManifestPacks(library_folder()).items() if i.kind is LibraryKind.VIDEO]
    assert len(videos) == 11
    for item in videos:
        info = FFprobeMediaProber(binaries.ffprobe).probe(item.path).info
        assert info.audio == () or not info.audio
        assert 0.3 <= info.duration <= 1.5 and info.video.height >= 246, item.item_id
        alpha = subprocess.run(
            [str(binaries.ffmpeg), "-v", "error", "-i", str(item.path), "-vf",
             "alphaextract,scale=16:16", "-pix_fmt", "gray", "-f", "rawvideo", "-"],
            check=True, capture_output=True, timeout=60,
        ).stdout  # fmt: skip
        assert min(alpha) < 40 and max(alpha) > 60, item.item_id


@pytest.mark.parametrize("fps", [24, 30, 60])
def test_shortest_bundled_sounds_reach_the_timeline_whole(binaries, tmp_path, fps):
    """Um clique de 12 ms é mais curto que um quadro: o silêncio posto no fim do arquivo é o
    que o arredondamento da timeline pode tirar, nunca o som."""
    packs = ManifestPacks(library_folder())
    shortest = sorted(
        (i for i in packs.items() if i.path.suffix == ".ogg"), key=lambda i: i.path.stat().st_size
    )[:25]
    library = LibraryUseCases(JsonLibraryStore(tmp_path / "biblioteca"), packs=packs)
    project = AceClipProject.create(
        "Curtos", frame_rate=FrameRate(fps), resolution=Resolution(320, 180)
    )
    for number, item in enumerate(shortest):
        source = FFprobeMediaProber(binaries.ffprobe).probe(library.file_for(item))
        project.add_media(source)
        execute(project, AddAudioAtCursor(source.media_id, number * fps))
        clip = next(c for c in project.timeline.clips() if c.media_id == source.media_id)
        samples = pcm(binaries, item.path, "anull")
        kept = clip.duration * RATE // fps
        peak = max(map(abs, samples))
        assert clip.duration >= 1, item.item_id
        assert max(map(abs, samples[kept:]), default=0) <= peak / 20, item.item_id
