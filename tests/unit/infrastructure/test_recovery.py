"""Recuperação depois de uma queda (Etapa 7.4): a cópia fica na pasta do app, sai quando não
há nada por salvar e volta como projeto não salvo, sem perder o backup de formato antigo."""

import json
import shutil
from fractions import Fraction
from pathlib import Path

import pytest

from app.application.use_cases import ProjectUseCases, Workspace
from app.application.use_cases.recovery import AutoRecovery
from app.domain.media import (
    MediaFingerprint,
    MediaInfo,
    MediaSource,
    VideoStreamInfo,
    new_media_id,
)
from app.domain.project import FrameRate, Resolution
from app.infrastructure.project_files import JsonProjectRepository
from app.infrastructure.project_files.recovery import FileRecoveryStore

FIXTURES = Path(__file__).parents[2] / "fixtures" / "projects"


def dead(_pid, _since):
    return False


def files(folder):
    return sorted(p.name for p in folder.iterdir()) if folder.exists() else []


@pytest.fixture
def setup(tmp_path, prompts):
    folder = tmp_path / "dados" / "recuperacao"
    workspace = Workspace(ProjectUseCases(JsonProjectRepository()), prompts)
    store = FileRecoveryStore(folder)
    return workspace, store, AutoRecovery(workspace, store, prompts), folder


def test_copy_is_written_only_when_something_changed_and_saving_removes_it(
    setup, tmp_path, prompts
):
    workspace, _store, auto, folder = setup
    workspace.new_project("Live", FrameRate.FPS_30, Resolution.FULL_HD)
    first = auto.snapshot()
    assert first is not None and auto.write(first)
    assert len(files(folder)) == 2
    assert auto.snapshot() is None  # nada mudou desde a cópia
    workspace.add_marker(10, "a")
    assert auto.snapshot() is not None
    prompts.save_paths.append(tmp_path / "live.aceclip")
    assert workspace.save()
    assert files(folder) == [] and files(tmp_path / "dados") == ["recuperacao"]
    assert files(tmp_path) == ["dados", "live.aceclip"]  # nada ao lado do projeto


def test_undoing_back_to_the_saved_state_removes_the_copy(setup, tmp_path, prompts):
    workspace, _store, auto, folder = setup
    workspace.new_project("Live", FrameRate.FPS_30, Resolution.FULL_HD)
    prompts.save_paths.append(tmp_path / "live.aceclip")
    workspace.save()
    workspace.add_marker(10, "a")
    assert auto.write(auto.snapshot())
    workspace.undo()
    assert files(folder) == []


def test_a_copy_made_before_a_discard_is_not_written_after_it(setup):
    workspace, store, auto, folder = setup
    workspace.new_project("Live", FrameRate.FPS_30, Resolution.FULL_HD)
    stale = auto.snapshot()
    auto.finish()  # salvou/fechou enquanto a cópia ia ser gravada
    assert store.write(stale) is False and files(folder) == []


def test_leftovers_skip_this_session_live_apps_and_unreadable_copies(tmp_path, prompts):
    folder = tmp_path / "recuperacao"
    workspace = Workspace(ProjectUseCases(JsonProjectRepository()), prompts)
    crashed = FileRecoveryStore(folder)
    auto = AutoRecovery(workspace, crashed, prompts)
    workspace.new_project("Caiu", FrameRate.FPS_30, Resolution.FULL_HD)
    auto.write(auto.snapshot())
    assert crashed.leftovers() == []  # a própria sessão não conta
    (folder / "estranha.json").write_text("{nao e json", encoding="utf-8")
    (folder / "estranha.aceclip").write_text("x", encoding="utf-8")
    assert FileRecoveryStore(folder, alive=lambda pid, since: True).leftovers() == []
    (entry,) = FileRecoveryStore(folder, alive=dead).leftovers()
    assert entry.name == "Caiu" and entry.original is None
    assert (folder / "estranha.json").exists()  # ilegível fica onde está


def test_recovered_project_is_unsaved_and_keeps_its_media(tmp_path, prompts):
    project_dir = tmp_path / "projetos"
    (project_dir / "midia").mkdir(parents=True)
    video = project_dir / "midia" / "jogo.mp4"
    video.write_bytes(b"x")
    workspace = Workspace(ProjectUseCases(JsonProjectRepository()), prompts)
    store = FileRecoveryStore(tmp_path / "recuperacao")
    auto = AutoRecovery(workspace, store, prompts)
    workspace.new_project("Live", FrameRate.FPS_30, Resolution.FULL_HD)
    info = MediaInfo(Fraction(10), VideoStreamInfo(0, "h264", 1920, 1080), ())
    source = MediaSource(new_media_id(), video, MediaFingerprint(1, 1), info)
    workspace.add_media(workspace.document, [source])
    original = project_dir / "live.aceclip"
    prompts.save_paths.append(original)
    workspace.save()
    workspace.add_marker(5, "depois de salvar")
    auto.write(auto.snapshot())
    (entry,) = FileRecoveryStore(tmp_path / "recuperacao", alive=dead).leftovers()
    after = Workspace(ProjectUseCases(JsonProjectRepository()), prompts)
    later = FileRecoveryStore(tmp_path / "recuperacao")
    assert AutoRecovery(after, later, prompts).recover(entry)
    document = after.document
    assert document.path == original and document.has_unsaved_changes
    assert [m.label for m in document.project.markers] == ["depois de salvar"]
    assert document.project.media[0].path == video
    # a cópia velha saiu; a desta sessão tomou o lugar
    names = files(tmp_path / "recuperacao")
    assert len(names) == 2 and entry.key not in "".join(names)


def test_recovered_old_format_project_still_backs_up_before_overwriting(tmp_path, prompts):
    original = tmp_path / "antigo.aceclip"
    shutil.copyfile(FIXTURES / "v8_reference.aceclip", original)
    before = original.read_bytes()
    workspace = Workspace(ProjectUseCases(JsonProjectRepository()), prompts)
    auto = AutoRecovery(workspace, FileRecoveryStore(tmp_path / "rec"), prompts)
    assert workspace.open_project(original)
    assert workspace.document.pending_backup_version == 8
    workspace.add_marker(3, "mudança")
    auto.write(auto.snapshot())
    meta = json.loads(next((tmp_path / "rec").glob("*.json")).read_text(encoding="utf-8"))
    assert meta["pending_backup_version"] == 8

    (entry,) = FileRecoveryStore(tmp_path / "rec", alive=dead).leftovers()
    again = Workspace(ProjectUseCases(JsonProjectRepository()), prompts)
    AutoRecovery(again, FileRecoveryStore(tmp_path / "rec"), prompts).recover(entry)
    assert again.document.pending_backup_version == 8
    assert again.save()
    assert (tmp_path / "antigo.v8-backup.aceclip").read_bytes() == before


def test_a_copy_left_by_an_older_aceclip_backs_up_the_original(tmp_path, prompts):
    """A 1.0.0 (formato 9) caiu, o usuário atualizou o app e recuperou: ela não marcou backup,
    porque para ela o 9 era o formato atual."""
    original = tmp_path / "jogo.aceclip"
    shutil.copyfile(FIXTURES / "v9_reference.aceclip", original)
    before = original.read_bytes()
    rec = tmp_path / "rec"
    rec.mkdir()
    shutil.copyfile(original, rec / "1-abc.aceclip")
    meta = {"pid": 1, "started": 1.0, "written_at": 2.0, "name": "jogo",
            "original": str(original), "pending_backup_version": None}  # fmt: skip
    (rec / "1-abc.json").write_text(json.dumps(meta), encoding="utf-8")
    (entry,) = FileRecoveryStore(rec, alive=dead).leftovers()
    workspace = Workspace(ProjectUseCases(JsonProjectRepository()), prompts)
    assert AutoRecovery(workspace, FileRecoveryStore(rec), prompts).recover(entry)
    assert workspace.document.pending_backup_version == 9
    assert workspace.save()
    assert (tmp_path / "jogo.v9-backup.aceclip").read_bytes() == before

    original.unlink()  # sem o arquivo antigo não há o que guardar
    (rec / "1-abc.json").write_text(json.dumps(meta), encoding="utf-8")
    shutil.copyfile(FIXTURES / "v9_reference.aceclip", rec / "1-abc.aceclip")
    entry = next(e for e in FileRecoveryStore(rec, alive=dead).leftovers() if e.key == "1-abc")
    other = Workspace(ProjectUseCases(JsonProjectRepository()), prompts)
    assert AutoRecovery(other, FileRecoveryStore(rec), prompts).recover(entry)
    assert other.document.pending_backup_version is None


def test_a_failed_write_is_tried_again_without_a_new_edit(setup):
    workspace, _store, auto, folder = setup
    workspace.new_project("Live", FrameRate.FPS_30, Resolution.FULL_HD)
    copy = auto.snapshot()
    auto.write_failed()  # disco cheio por um instante
    again = auto.snapshot()
    assert copy is not None and again is not None and auto.write(again)
    assert len(files(folder)) == 2


def test_a_copy_older_than_the_saved_file_is_flagged(tmp_path, prompts):
    import os
    import time

    from app.ui.recovery_controller import describe_entry

    original = tmp_path / "live.aceclip"
    workspace = Workspace(ProjectUseCases(JsonProjectRepository()), prompts)
    auto = AutoRecovery(workspace, FileRecoveryStore(tmp_path / "rec"), prompts)
    workspace.new_project("Live", FrameRate.FPS_30, Resolution.FULL_HD)
    prompts.save_paths.append(original)
    workspace.save()
    workspace.add_marker(1, "x")
    auto.write(auto.snapshot())
    (entry,) = FileRecoveryStore(tmp_path / "rec", alive=dead).leftovers()
    assert not entry.is_older_than_original
    later = time.time() + 120  # salvo de novo depois da cópia (por outra sessão)
    os.utime(original, (later, later))
    (entry,) = FileRecoveryStore(tmp_path / "rec", alive=dead).leftovers()
    assert entry.is_older_than_original
    assert "salvo depois desta cópia" in describe_entry(entry)


def test_relative_media_never_resolves_against_the_recovery_folder(tmp_path, prompts):
    """Mídia que sumiu continua apontando para onde estava, não para a pasta da cópia."""
    workspace = Workspace(ProjectUseCases(JsonProjectRepository()), prompts)
    rec = tmp_path / "rec"
    auto = AutoRecovery(workspace, FileRecoveryStore(rec), prompts)
    workspace.new_project("Live", FrameRate.FPS_30, Resolution.FULL_HD)
    project_dir = tmp_path / "proj"
    (project_dir / "midia").mkdir(parents=True)
    gone = project_dir / "midia" / "jogo.mp4"
    info = MediaInfo(Fraction(10), VideoStreamInfo(0, "h264", 1920, 1080), ())
    workspace.add_media(
        workspace.document, [MediaSource(new_media_id(), gone, MediaFingerprint(1, 1), info)]
    )
    prompts.save_paths.append(project_dir / "live.aceclip")
    workspace.save()
    workspace.add_marker(2, "y")
    auto.write(auto.snapshot())
    (rec / "midia").mkdir()
    # isca do mesmo tamanho na pasta da cópia: seria aceita se a base fosse esta pasta
    (rec / "midia" / "jogo.mp4").write_bytes(b"x")
    (entry,) = FileRecoveryStore(rec, alive=dead).leftovers()
    after = Workspace(ProjectUseCases(JsonProjectRepository()), prompts)
    AutoRecovery(after, FileRecoveryStore(rec), prompts).recover(entry)
    assert after.document.project.media[0].path == gone
