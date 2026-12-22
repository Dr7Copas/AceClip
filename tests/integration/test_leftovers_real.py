"""A exportação anota a pasta de trabalho enquanto roda e tira a anotação no fim, mesmo com
erro; a abertura do app apaga as sobras em background."""

import os

import pytest
from tests.integration.test_render_real import binaries, make

from app.application.commands.timeline import AddMediaToTimeline, execute
from app.application.use_cases import ExportService
from app.core.application import start_leftover_cleanup
from app.core.bootstrap import bootstrap_runtime
from app.domain.export.plan import RenderError
from app.domain.project import AceClipProject, FrameRate, Resolution
from app.infrastructure.ffmpeg import FFmpegRenderer, FFprobeMediaProber
from app.infrastructure.filesystem import APP_HOME_ENV
from app.infrastructure.filesystem.leftovers import RenderJournal

__all__ = ["binaries", "make"]
pytestmark = pytest.mark.integration


def project_of(binaries, make):
    path = make("p.mp4", "-f", "lavfi", "-i", "color=gray:s=160x90:d=1:r=30",
                "-c:v", "libx264", "-pix_fmt", "yuv420p")  # fmt: skip
    project = AceClipProject.create(
        "P", frame_rate=FrameRate.FPS_30, resolution=Resolution(320, 180)
    )
    source = FFprobeMediaProber(binaries.ffprobe).probe(path)
    project.add_media(source)
    execute(project, AddMediaToTimeline(source.media_id))
    return project


def test_export_is_recorded_while_it_runs(binaries, make, tmp_path):
    journal = RenderJournal(tmp_path / "dados")
    renderer = FFmpegRenderer(binaries.ffmpeg, journal=journal)
    seen = []
    original = renderer._render_parts

    def watching(plan, work, temporary, on_progress, check_cancelled, *encoder):
        seen.append([entry["paths"] for entry in journal.entries()])
        return original(plan, work, temporary, on_progress, check_cancelled, *encoder)

    renderer._render_parts = watching
    service = ExportService(renderer)
    project = project_of(binaries, make)
    plan, output = service.prepare(project, tmp_path / "saida")
    service.run(plan, output)
    ((paths,),) = seen
    assert os.path.basename(paths[0]).startswith(".aceclip-render-") and paths[1].endswith(
        ".tmp.mp4"
    )
    assert journal.entries() == [] and output.is_file()

    def failing(*_args):
        raise RenderError("falhou")

    renderer._render_parts = failing
    with pytest.raises(RenderError):
        service.run(plan, tmp_path / "outra.mp4")
    assert journal.entries() == []
    assert not [p for p in tmp_path.iterdir() if p.name.startswith(".aceclip-render-")]


def test_app_start_cleans_in_background(tmp_path, isolated_logging):
    context = bootstrap_runtime({**os.environ, APP_HOME_ENV: str(tmp_path / "home")})
    try:
        work = tmp_path / ".aceclip-render-velha"
        work.mkdir()
        journal = RenderJournal(context.paths.data_dir)
        journal.begin([work])
        journal.replace([{**journal.entries()[0], "pid": 2**22 + 7}])  # processo que acabou
        start_leftover_cleanup(context)
        assert context.tasks.shutdown(wait=True, timeout=10)
        assert not work.exists() and journal.entries() == []
    finally:
        for manager in (
            context.thumbnail_tasks,
            context.visual_tasks,
            context.analysis_tasks,
            context.export_tasks,
            context.model_tasks,
            context.footage_tasks,
        ):
            manager.shutdown(wait=True, timeout=10)
