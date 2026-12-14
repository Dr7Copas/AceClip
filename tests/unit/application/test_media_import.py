from pathlib import Path

import pytest

from app.application.use_cases import MediaImporter, ProjectUseCases, Workspace
from app.domain.media import MediaProbeError
from app.domain.project import FrameRate, Resolution
from app.infrastructure.project_files import JsonProjectRepository

PATHS = [Path(r"C:\m\a.mp4"), Path(r"C:\m\ruim.mp4"), Path(r"C:\m\b.mp4")]


def test_read_keeps_good_files_and_reports_bad_ones(prober):
    seen = []

    batch = MediaImporter(prober).read(PATHS, lambda d, t, n: seen.append((d, t, n)))

    assert [s.path for s in batch.sources] == [PATHS[0], PATHS[2]]
    assert [(f.path, f.message) for f in batch.failures] == [(PATHS[1], "Arquivo corrompido.")]
    assert seen == [(0, 3, "a.mp4"), (1, 3, "ruim.mp4"), (2, 3, "b.mp4")]


def test_unexpected_error_does_not_lose_other_files(prober, caplog):
    original = prober.probe

    def probe(path, check_cancelled=None):
        if path.name == "a.mp4":
            raise RuntimeError("bug")
        return original(path)

    prober.probe = probe

    batch = MediaImporter(prober).read([PATHS[0], PATHS[2]])

    assert len(batch.sources) == 1
    assert "inesperado" in batch.failures[0].message
    assert "Falha inesperada" in caplog.text


def test_cancel_stops_reading(prober):
    calls = []

    def check():
        calls.append(1)
        if len(calls) > 1:
            raise InterruptedError

    with pytest.raises(InterruptedError):
        MediaImporter(prober).read(PATHS, check_cancelled=check)


def test_unavailable_importer():
    importer = MediaImporter(None, "sem FFmpeg")
    assert not importer.available
    with pytest.raises(MediaProbeError, match="sem FFmpeg"):
        importer.read(PATHS)


@pytest.fixture
def workspace(prompts):
    workspace = Workspace(ProjectUseCases(JsonProjectRepository()), prompts)
    workspace.new_project("P", FrameRate.FPS_30, Resolution.FULL_HD)
    return workspace


def test_add_media_notifies_and_skips_same_file_in_any_case(workspace, prober):
    document = workspace.document
    seen = []
    workspace.subscribe(seen.append)
    batch = MediaImporter(prober).read([PATHS[0], Path(r"c:\M\A.MP4")])

    assert workspace.add_media(document, batch.sources) == (1, 1)
    assert workspace.add_media(document, batch.sources) == (0, 2)
    assert len(document.project.media) == 1
    assert len(seen) == 1


def test_add_media_to_replaced_document_does_nothing(workspace, prober, prompts):
    old = workspace.document
    batch = MediaImporter(prober).read([PATHS[0]])
    old.saved_modified_at = old.project.modified_at
    workspace.new_project("Outro", FrameRate.FPS_30, Resolution.FULL_HD)

    assert workspace.add_media(old, batch.sources) == (0, 0)
    assert workspace.document.project.media == ()


def test_import_marks_saved_project_as_changed(workspace, prober, prompts, tmp_path):
    prompts.save_paths.append(tmp_path / "p")
    workspace.save()
    assert not workspace.needs_save_prompt

    workspace.add_media(workspace.document, MediaImporter(prober).read([PATHS[0]]).sources)

    assert workspace.needs_save_prompt
    assert workspace.save()
    assert workspace.open_project(tmp_path / "p.aceclip")
    assert len(workspace.document.project.media) == 1


def test_remove_unknown_media_shows_error(workspace, prompts):
    assert not workspace.remove_media("x")
    assert prompts.errors[0][0] == "Remover mídia"


def test_cancel_during_a_read_is_not_reported_as_failure(prober, caplog):
    class Stop(Exception):
        pass

    state = {"cancelled": False}

    def probe(path, check_cancelled=None):
        state["cancelled"] = True
        check_cancelled()

    def check():
        if state["cancelled"]:
            raise Stop

    prober.probe = probe

    with pytest.raises(Stop):
        MediaImporter(prober).read(PATHS, check_cancelled=check)
    assert "Falha inesperada" not in caplog.text
