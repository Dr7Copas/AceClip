"""Sons nos cortes medidos no arquivo exportado: o ponto forte cai no corte, o vídeo não cresce,
muitos sons exportam e o projeto salva e reabre."""

import pytest
from tests.integration.test_library_real import RATE, envelope, pcm
from tests.integration.test_render_real import binaries, export, make, probe, project_with

from app.application.commands.timeline import SplitClip, execute
from app.application.use_cases import LibraryUseCases
from app.application.use_cases.auto_motion import video_track_options
from app.application.use_cases.cut_sounds import ChosenSound, SoundPlan, plan_cut_sounds
from app.core.bootstrap import library_folder
from app.domain.library import LibraryKind
from app.domain.project import FrameRate, Resolution
from app.domain.timeline import TrackKind
from app.infrastructure.ffmpeg import FFprobeMediaProber
from app.infrastructure.library import JsonLibraryStore, ManifestPacks
from app.infrastructure.project_files import JsonProjectRepository

__all__ = ["binaries", "make"]  # fixtures reaproveitadas
pytestmark = pytest.mark.integration
WINDOW = RATE // 200  # 5 ms


@pytest.fixture
def library(tmp_path):
    return LibraryUseCases(
        JsonLibraryStore(tmp_path / "biblioteca"), packs=ManifestPacks(library_folder())
    )


def silent_project(binaries, make, seconds, cuts, rate):
    video = make(
        "mudo.mp4", "-f", "lavfi", "-i", "color=c=gray:s=320x180:r=30", "-t", str(seconds),
        "-c:v", "libx264", "-preset", "ultrafast", "-pix_fmt", "yuv420p",
    )  # fmt: skip
    project = project_with(binaries, [(video, None)], rate=rate, resolution=Resolution(320, 180))
    for frame in cuts:
        clips = next(t for t in project.timeline.tracks if t.kind is TrackKind.VIDEO).clips
        execute(project, SplitClip(clips[-1].clip_id, frame))
    return project


def put(binaries, library, project, names, beats=(), **choices):
    items = {i.name: i for i in library.items(LibraryKind.SOUND)}
    prober = FFprobeMediaProber(binaries.ffprobe)
    sounds = [
        ChosenSound(n, prober.probe(library.file_for(items[n])), items[n].sync_seconds)
        for n in names
    ]
    track = video_track_options(project.timeline)[0][0]
    result = plan_cut_sounds(project, sounds, SoundPlan(track, **choices), beats)
    project.restore(result.applied_to(project.state()))
    return result


def loudest(binaries, path, start, end):
    """Segundo do ponto mais forte entre ``start`` e ``end``."""
    levels = envelope(pcm(binaries, path, "anull"), WINDOW)
    first, last = round(start * 200), round(end * 200)
    part = levels[first:last]
    return (first + part.index(max(part)) + 0.5) * WINDOW / RATE


@pytest.mark.parametrize("rate", [FrameRate.FPS_30, FrameRate.NTSC_29_97])
@pytest.mark.parametrize(
    "name", ["Whoosh rápido e forte", "Whoosh lento e forte", "Zoom in", "Whoosh (passagem)",
             "Whoosh curto", "Impacto"]
)  # fmt: skip
def test_the_loudest_point_is_on_the_cut(binaries, make, library, tmp_path, name, rate):
    project = silent_project(binaries, make, 5, [73], rate)
    result = put(binaries, library, project, [name])
    assert result.placed == 1
    output = export(binaries, project, tmp_path / "saida.mp4")
    at = 73 / rate.as_float()
    # meio quadro de arredondamento, mais a largura do pico
    assert loudest(binaries, output, 0, 5) == pytest.approx(at, abs=0.045)


def test_close_cuts_first_frames_and_the_end_of_the_video(binaries, make, library, tmp_path):
    cuts = [15, 45, 75, 145]
    project = silent_project(binaries, make, 5, cuts, FrameRate.FPS_30)
    result = put(binaries, library, project, ["Impacto", "Subida 2 s forte"], interval_ms=0)
    assert result.placed == 4 and result.shortened
    output = export(binaries, project, tmp_path / "saida.mp4")
    streams, _format = probe(binaries, output)
    assert int(streams["video"]["nb_read_frames"]) == 150
    # a subida (2º corte) não apaga o impacto do 1º nem do 3º
    for frame in (15, 75):
        assert loudest(binaries, output, frame / 30 - 0.1, frame / 30 + 0.4) == pytest.approx(
            frame / 30, abs=0.045
        )


def test_hundreds_of_sounds_export_and_the_project_reopens(binaries, make, library, tmp_path):
    cuts = list(range(15, 6000, 20))
    project = silent_project(binaries, make, 200, cuts, FrameRate.FPS_30)
    result = put(
        binaries, library, project, ["Impacto", "Whoosh curto", "Boom forte"], interval_ms=0
    )
    assert result.placed == len(cuts) == 300 and len(result.new_media) == 3
    path = tmp_path / "sons.aceclip"
    JsonProjectRepository().save(project, path)
    assert JsonProjectRepository().load(path).timeline == project.timeline
    output = export(binaries, project, tmp_path / "saida.mp4")
    levels = envelope(pcm(binaries, output, "anull"), WINDOW)
    quiet = [
        f for f in cuts if max(levels[round(f / 30 * 200) - 8 : round(f / 30 * 200) + 9]) < 300
    ]
    assert quiet == []
