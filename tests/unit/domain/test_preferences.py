from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from app.domain.errors import DomainValidationError
from app.domain.preferences import (
    DEFAULT_RECENT_PROJECTS_LIMIT,
    AppSettings,
    RecentProject,
    RecentProjects,
    path_key,
)
from app.domain.project import FrameRate, Resolution

T0 = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)


def entry(path, minutes=0, name="Projeto"):
    return RecentProject(Path(path), name, T0 + timedelta(minutes=minutes))


def test_settings_defaults():
    settings = AppSettings()
    assert settings.new_project_frame_rate == FrameRate.FPS_30
    assert settings.new_project_resolution == Resolution.FULL_HD
    assert settings.recent_projects_limit == DEFAULT_RECENT_PROJECTS_LIMIT


@pytest.mark.parametrize("limit", [0, 51, True, 2.0, "5"])
def test_settings_reject_invalid_limit(limit):
    with pytest.raises(DomainValidationError):
        AppSettings(recent_projects_limit=limit)


def test_settings_reject_wrong_types():
    with pytest.raises(DomainValidationError):
        AppSettings(new_project_frame_rate=30)
    with pytest.raises(DomainValidationError):
        AppSettings(new_project_resolution=(1920, 1080))


def test_path_key_ignores_case_and_separators():
    assert path_key(r"C:\Vídeos\Área\a.aceclip") == path_key("c:/VÍDEOS/área/A.ACECLIP")


def test_recent_project_validation():
    with pytest.raises(DomainValidationError):
        RecentProject(Path("relativo.aceclip"), "x", T0)
    with pytest.raises(DomainValidationError):
        RecentProject(Path(r"C:\a.aceclip"), "  ", T0)
    with pytest.raises(DomainValidationError):
        RecentProject(Path(r"C:\a.aceclip"), "x", datetime(2026, 1, 1))
    assert RecentProject(Path(r"C:\a.aceclip"), "  Nome ", T0).name == "Nome"


def test_record_moves_to_top_without_duplicates():
    recent = RecentProjects((entry(r"C:\a.aceclip"), entry(r"C:\b.aceclip")))

    updated = recent.record(entry(r"c:\B.ACECLIP", 5, "Novo nome"), limit=10)

    assert [e.name for e in updated.entries] == ["Novo nome", "Projeto"]
    assert [e.key for e in updated.entries] == [
        path_key(r"C:\b.aceclip"),
        path_key(r"C:\a.aceclip"),
    ]


def test_record_applies_limit():
    recent = RecentProjects()
    for i in range(5):
        recent = recent.record(entry(rf"C:\p{i}.aceclip", i), limit=3)
    assert [e.path.name for e in recent.entries] == ["p4.aceclip", "p3.aceclip", "p2.aceclip"]


def test_without_and_truncated():
    recent = RecentProjects((entry(r"C:\a.aceclip"), entry(r"C:\b.aceclip")))
    assert len(recent.without(r"c:\A.aceclip")) == 1
    assert len(recent.truncated(1)) == 1
    assert len(recent.truncated(0)) == 0


def test_duplicate_paths_rejected():
    with pytest.raises(DomainValidationError):
        RecentProjects((entry(r"C:\a.aceclip"), entry(r"c:\A.aceclip")))


def test_card_choice_is_a_boolean():
    assert AppSettings().export_with_gpu is True
    with pytest.raises(DomainValidationError):
        AppSettings(export_with_gpu="sim")
