import threading
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from app.application.use_cases import (
    PreferencesOperationError,
    RecentProjectsUseCases,
    SettingsUseCases,
)
from app.domain.preferences import AppSettings, RecentProjects
from app.domain.project import FrameRate
from app.infrastructure.preferences import JsonPreferencesStore, PreferencesWriteError

T0 = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)


class Clock:
    def __init__(self):
        self.now = T0

    def __call__(self):
        self.now += timedelta(seconds=1)
        return self.now


class FailingStore(JsonPreferencesStore):
    def save_settings(self, settings):
        raise PreferencesWriteError("Disco cheio")

    def save_recent(self, recent):
        raise PreferencesWriteError("Disco cheio")


@pytest.fixture
def store(tmp_path):
    return JsonPreferencesStore(tmp_path / "config")


def make_recent(store, limit=10, existing=()):
    existing = {str(p) for p in existing}
    return RecentProjectsUseCases(
        store, limit=lambda: limit, clock=Clock(), exists=lambda p: str(p) in existing
    )


# --- configurações --------------------------------------------------------------------
def test_settings_start_with_defaults_without_writing(store):
    settings = SettingsUseCases(store)
    assert settings.current == AppSettings()
    assert not store.settings_path.exists()


def test_settings_update_persists(store):
    settings = SettingsUseCases(store)

    settings.update(recent_projects_limit=5, new_project_frame_rate=FrameRate.FPS_60)

    assert SettingsUseCases(store).current == AppSettings(
        new_project_frame_rate=FrameRate.FPS_60, recent_projects_limit=5
    )


def test_settings_update_without_change_writes_nothing(store):
    SettingsUseCases(store).update(recent_projects_limit=10)
    assert not store.settings_path.exists()


@pytest.mark.parametrize("changes", [{"recent_projects_limit": 0}, {"tema": "escuro"}])
def test_settings_invalid_update_keeps_previous(store, changes):
    settings = SettingsUseCases(store)
    with pytest.raises(PreferencesOperationError):
        settings.update(**changes)
    assert settings.current == AppSettings()


def test_settings_write_failure_keeps_previous_value(tmp_path):
    settings = SettingsUseCases(FailingStore(tmp_path))

    with pytest.raises(PreferencesOperationError, match="Disco cheio"):
        settings.update(recent_projects_limit=3)

    assert settings.current.recent_projects_limit == 10


# --- projetos recentes -------------------------------------------------------------
def test_record_and_list_most_recent_first(store, tmp_path):
    a, b = tmp_path / "a.aceclip", tmp_path / "Vídeos" / "b.aceclip"
    recent = make_recent(store, existing=[a])

    recent.record(a, "A")
    recent.record(b, "B")

    entries = recent.list()
    assert [(e.name, e.exists) for e in entries] == [("B", False), ("A", True)]
    assert entries[0].path == b


def test_record_same_path_different_case_updates_entry(store, tmp_path):
    recent = make_recent(store)
    recent.record(tmp_path / "Projeto.aceclip", "Antigo")
    recent.record(Path(str(tmp_path / "PROJETO.ACECLIP")), "Novo")

    assert [e.name for e in recent.list()] == ["Novo"]


def test_lowering_limit_truncates_list(store, tmp_path):
    full = make_recent(store, limit=10)
    for i in range(6):
        full.record(tmp_path / f"p{i}.aceclip", f"P{i}")

    small = make_recent(store, limit=2)
    assert [e.name for e in small.list()] == ["P5", "P4"]
    small.record(tmp_path / "novo.aceclip", "Novo")
    assert len(store.load_recent()) == 2


def test_remove_and_clear(store, tmp_path):
    recent = make_recent(store)
    recent.record(tmp_path / "a.aceclip", "A")
    recent.record(tmp_path / "b.aceclip", "B")

    recent.remove(tmp_path / "A.ACECLIP")
    assert [e.name for e in recent.list()] == ["B"]
    recent.clear()
    assert recent.list() == []


def test_missing_entries_are_kept(store, tmp_path):
    recent = make_recent(store, existing=[])
    recent.record(tmp_path / "sumiu.aceclip", "Sumiu")

    assert [(e.name, e.exists) for e in recent.list()] == [("Sumiu", False)]


def test_record_rereads_file_changed_by_other_instance(store, tmp_path):
    first = make_recent(store)
    second = make_recent(store)

    first.record(tmp_path / "a.aceclip", "A")
    second.record(tmp_path / "b.aceclip", "B")

    assert [e.name for e in first.list()] == ["B", "A"]


def test_concurrent_records_do_not_lose_entries(store, tmp_path):
    recent = make_recent(store, limit=50)
    threads = [
        threading.Thread(target=recent.record, args=(tmp_path / f"p{i}.aceclip", f"P{i}"))
        for i in range(20)
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join(5)

    assert len(recent.list()) == 20


def test_record_failure_raises_operation_error(tmp_path):
    recent = make_recent(FailingStore(tmp_path))
    with pytest.raises(PreferencesOperationError, match="Disco cheio"):
        recent.record(tmp_path / "a.aceclip", "A")


def test_record_rejects_relative_path(store):
    with pytest.raises(PreferencesOperationError):
        make_recent(store).record(Path("relativo.aceclip"), "X")
    assert store.load_recent() == RecentProjects()
