import copy
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from app.application.use_cases import ProjectOperationError, ProjectUseCases
from app.domain.project import FrameRate, Resolution
from app.infrastructure.project_files import JsonProjectRepository, MigrationResult

T0 = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)


class Clock:
    def __init__(self):
        self.now = T0

    def __call__(self):
        return self.now

    def tick(self):
        self.now += timedelta(seconds=1)
        return self.now


@pytest.fixture
def clock():
    return Clock()


@pytest.fixture
def use_cases(clock):
    return ProjectUseCases(JsonProjectRepository(), clock=clock)


def _files(folder):
    return sorted(p.name for p in folder.iterdir())


# --- criar -------------------------------------------------------------------------


def test_create_returns_unsaved_document(use_cases):
    document = use_cases.create("Shorts", FrameRate.FPS_60, Resolution.VERTICAL_FULL_HD)

    assert document.display_name == "Shorts"
    assert document.project.created_at == T0
    assert document.path is None
    assert not document.is_saved_to_disk
    assert document.has_unsaved_changes


def test_create_with_invalid_name_is_user_error(use_cases):
    with pytest.raises(ProjectOperationError, match="vazio"):
        use_cases.create("   ")


# --- salvar ------------------------------------------------------------------------


def test_save_without_path_asks_for_save_as(use_cases):
    with pytest.raises(ProjectOperationError, match="Salvar como"):
        use_cases.save(use_cases.create())


def test_save_as_adds_extension_and_tracks_state(use_cases, tmp_path):
    document = use_cases.create("Meu vídeo")

    result = use_cases.save_as(document, tmp_path / "meu video")

    assert result.path == tmp_path / "meu video.aceclip"
    assert result.backup_path is None
    assert document.path == result.path
    assert not document.has_unsaved_changes
    assert _files(tmp_path) == ["meu video.aceclip"]


def test_save_as_keeps_existing_extension_case(use_cases, tmp_path):
    result = use_cases.save_as(use_cases.create(), tmp_path / "X.AceClip")
    assert result.path.name == "X.AceClip"


def test_relative_path_becomes_absolute(use_cases, tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    result = use_cases.save_as(use_cases.create(), "relativo")
    assert result.path.is_absolute()
    assert result.path == tmp_path / "relativo.aceclip"


def test_changes_mark_document_dirty_until_saved(use_cases, clock, tmp_path):
    document = use_cases.create()
    use_cases.save_as(document, tmp_path / "p.aceclip")

    document.project.rename("Novo nome", clock=lambda: clock.tick())
    assert document.has_unsaved_changes

    use_cases.save(document)
    assert not document.has_unsaved_changes
    assert use_cases.open(tmp_path / "p.aceclip").display_name == "Novo nome"


def test_storage_errors_become_operation_errors(use_cases, tmp_path):
    with pytest.raises(ProjectOperationError, match="pasta não existe") as error:
        use_cases.save_as(use_cases.create(), tmp_path / "nao_existe" / "p.aceclip")
    assert error.value.path == tmp_path / "nao_existe" / "p.aceclip"


def test_failed_save_keeps_document_state(use_cases, tmp_path):
    document = use_cases.create()
    with pytest.raises(ProjectOperationError):
        use_cases.save_as(document, tmp_path / "nao_existe" / "p.aceclip")
    assert document.path is None
    assert document.has_unsaved_changes


# --- abrir -------------------------------------------------------------------------


def test_open_round_trip(use_cases, tmp_path):
    document = use_cases.create("Ida e volta", FrameRate.NTSC_29_97, Resolution.UHD_4K)
    use_cases.save_as(document, tmp_path / "p.aceclip")

    opened = use_cases.open(tmp_path / "p.aceclip")

    assert opened.project == document.project
    assert opened.project.frame_rate == FrameRate.NTSC_29_97
    assert opened.path == tmp_path / "p.aceclip"
    assert not opened.has_unsaved_changes
    assert opened.pending_backup_version is None


def test_open_errors_have_user_message_and_path(use_cases, tmp_path):
    path = tmp_path / "quebrado.aceclip"
    path.write_text("{", encoding="utf-8")
    with pytest.raises(ProjectOperationError, match="corrompido") as error:
        use_cases.open(path)
    assert error.value.path == path


def test_open_missing_file(use_cases, tmp_path):
    with pytest.raises(ProjectOperationError, match="não encontrado"):
        use_cases.open(tmp_path / "x.aceclip")


# --- projeto migrado: backup antes de sobrescrever ----------------------------------


@pytest.fixture
def migrated_file(tmp_path, valid_document):
    """Arquivo 'antigo' simulado: um migrador falso converte 'titulo' -> 'name'."""
    old = copy.deepcopy(valid_document)
    old["titulo"] = old.pop("name")
    path = tmp_path / "antigo.aceclip"
    path.write_text(json.dumps(old), encoding="utf-8")

    def fake_migrate(data, _path):
        document = copy.deepcopy(data)
        if "titulo" in document:
            document["name"] = document.pop("titulo")
            return MigrationResult(document, source_version=0, applied=(0,))
        return MigrationResult(document, source_version=1, applied=())

    return path, ProjectUseCases(JsonProjectRepository(migrate=fake_migrate))


def test_open_migrated_marks_pending_backup(migrated_file):
    path, use_cases = migrated_file
    document = use_cases.open(path)
    assert document.pending_backup_version == 0
    assert document.display_name == "Projeto"


def test_saving_migrated_over_original_creates_backup_once(migrated_file, tmp_path):
    path, use_cases = migrated_file
    original = path.read_bytes()
    document = use_cases.open(path)

    first = use_cases.save(document)
    second = use_cases.save(document)

    assert first.backup_path == tmp_path / "antigo.v0-backup.aceclip"
    assert first.backup_path.read_bytes() == original
    assert second.backup_path is None
    assert document.pending_backup_version is None
    assert _files(tmp_path) == ["antigo.aceclip", "antigo.v0-backup.aceclip"]
    assert json.loads(path.read_text(encoding="utf-8"))["format_version"] == 12


def test_save_as_elsewhere_leaves_original_untouched_without_backup(migrated_file, tmp_path):
    path, use_cases = migrated_file
    original = path.read_bytes()
    document = use_cases.open(path)

    result = use_cases.save_as(document, tmp_path / "novo.aceclip")

    assert result.backup_path is None
    assert path.read_bytes() == original
    assert document.pending_backup_version is None
    assert _files(tmp_path) == ["antigo.aceclip", "novo.aceclip"]


def test_save_as_same_file_with_different_case_still_backs_up(migrated_file, tmp_path):
    path, use_cases = migrated_file
    document = use_cases.open(path)

    result = use_cases.save_as(document, tmp_path / "ANTIGO.aceclip")

    assert result.backup_path is not None


def test_failed_backup_does_not_overwrite_original(migrated_file, monkeypatch):
    path, use_cases = migrated_file
    original = path.read_bytes()
    document = use_cases.open(path)

    def broken_backup(_self, _path, _version):
        from app.infrastructure.project_files import ProjectWriteError

        raise ProjectWriteError("Disco cheio", _path)

    monkeypatch.setattr(JsonProjectRepository, "backup", broken_backup)
    with pytest.raises(ProjectOperationError, match="Disco cheio"):
        use_cases.save(document)

    assert path.read_bytes() == original
    assert document.pending_backup_version == 0


# --- padrões de configurações e uso registrado ------------------------------------
def test_create_uses_settings_defaults(clock):
    from app.domain.preferences import AppSettings

    settings = AppSettings(FrameRate.FPS_60, Resolution.VERTICAL_FULL_HD)
    use_cases = ProjectUseCases(JsonProjectRepository(), clock=clock, settings=lambda: settings)

    project = use_cases.create().project
    explicit = use_cases.create(frame_rate=FrameRate.PAL_25).project

    assert (project.frame_rate, project.resolution) == (
        FrameRate.FPS_60,
        Resolution.VERTICAL_FULL_HD,
    )
    assert (explicit.frame_rate, explicit.resolution) == (
        FrameRate.PAL_25,
        Resolution.VERTICAL_FULL_HD,
    )


def test_project_use_is_reported_after_open_and_save_only(clock, tmp_path):
    used = []
    use_cases = ProjectUseCases(
        JsonProjectRepository(), clock=clock, on_project_used=lambda p, n: used.append((p, n))
    )
    document = use_cases.create("Clipe")
    assert used == []

    result = use_cases.save_as(document, tmp_path / "clipe")
    use_cases.save(document)
    use_cases.open(result.path)

    assert used == [(result.path, "Clipe")] * 3


def test_failed_operations_are_not_reported(clock, tmp_path):
    used = []
    use_cases = ProjectUseCases(
        JsonProjectRepository(), clock=clock, on_project_used=lambda p, n: used.append(p)
    )
    with pytest.raises(ProjectOperationError):
        use_cases.open(tmp_path / "nao_existe.aceclip")
    assert used == []


def test_report_failure_never_breaks_open_or_save(clock, tmp_path, caplog):
    def broken(path, name):
        raise OSError("APPDATA somente leitura")

    use_cases = ProjectUseCases(JsonProjectRepository(), clock=clock, on_project_used=broken)
    document = use_cases.create("Clipe")

    result = use_cases.save_as(document, tmp_path / "clipe")
    reopened = use_cases.open(result.path)

    assert result.path.is_file()
    assert reopened.display_name == "Clipe"
    assert any("registrar uso" in r.getMessage() for r in caplog.records)


def test_saving_a_real_v1_project_backs_it_up_and_upgrades(tmp_path):
    original = (
        Path(__file__).resolve().parents[2] / "fixtures" / "projects" / "v1_reference.aceclip"
    ).read_bytes()
    path = tmp_path / "antigo.aceclip"
    path.write_bytes(original)
    use_cases = ProjectUseCases(JsonProjectRepository())

    result = use_cases.save(use_cases.open(path))

    assert result.backup_path == tmp_path / "antigo.v1-backup.aceclip"
    assert result.backup_path.read_bytes() == original
    assert json.loads(path.read_text(encoding="utf-8"))["format_version"] == 12
    assert use_cases.open(path).pending_backup_version is None


def test_saving_a_v2_project_backs_it_up_and_upgrades(tmp_path):
    original = (
        Path(__file__).resolve().parents[2] / "fixtures" / "projects" / "v2_reference.aceclip"
    ).read_bytes()
    path = tmp_path / "antigo.aceclip"
    path.write_bytes(original)
    use_cases = ProjectUseCases(JsonProjectRepository())

    result = use_cases.save(use_cases.open(path))

    assert result.backup_path == tmp_path / "antigo.v2-backup.aceclip"
    assert result.backup_path.read_bytes() == original
    assert json.loads(path.read_text(encoding="utf-8"))["format_version"] == 12
    assert use_cases.open(path).pending_backup_version is None
