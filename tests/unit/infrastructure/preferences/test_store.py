import json
import logging
from datetime import UTC, datetime
from pathlib import Path

import pytest

from app.domain.preferences import AppSettings, RecentProject, RecentProjects
from app.domain.project import FrameRate, Resolution
from app.infrastructure.preferences import (
    RECENT_PROJECTS_FILE,
    SETTINGS_FILE,
    JsonPreferencesStore,
    PreferencesWriteError,
)

T0 = datetime(2026, 12, 5, 12, 0, tzinfo=UTC)


@pytest.fixture
def store(tmp_path):
    return JsonPreferencesStore(tmp_path / "config")


def test_missing_files_give_defaults_and_write_nothing(store, tmp_path):
    assert store.load_settings() == AppSettings()
    assert store.load_recent() == RecentProjects()
    assert not (tmp_path / "config").exists()


def test_settings_round_trip(store):
    settings = AppSettings(FrameRate.NTSC_29_97, Resolution.VERTICAL_FULL_HD, 5)

    store.save_settings(settings)

    assert store.load_settings() == settings
    data = json.loads(store.settings_path.read_text(encoding="utf-8"))
    assert data["format_name"] == "AceClip.settings"
    assert (
        data["format_version"] == 3
        and data["shortcuts"] == {}
        and data["export"] == {"use_gpu": True}
    )
    assert data["new_project"]["frame_rate"] == {"numerator": 30000, "denominator": 1001}


def test_recent_round_trip_with_non_ascii_paths(store):
    recent = RecentProjects(
        (
            RecentProject(Path(r"C:\Users\Ana\Área de Trabalho\Férias.aceclip"), "Férias", T0),
            RecentProject(Path(r"D:\Vídeos\Clipe.aceclip"), "Clipe", T0),
        )
    )

    store.save_recent(recent)

    assert store.load_recent() == recent
    text = store.recent_projects_path.read_text(encoding="utf-8")
    assert "Área de Trabalho" in text
    assert '"2026-12-05T12:00:00Z"' in text


@pytest.mark.parametrize(
    "content",
    [
        b"{nao e json",
        b"\xff\xfe\x00",
        b"[]",
        b'{"format_name": "Outro", "format_version": 1}',
        b'{"format_name": "AceClip.settings", "format_version": 0}',
        b'{"format_name": "AceClip.settings", "format_version": 1}',
        json.dumps(
            {
                "format_name": "AceClip.settings",
                "format_version": 1,
                "new_project": {
                    "frame_rate": {"numerator": 30, "denominator": 1},
                    "resolution": {"width": 1921, "height": 1080},
                },
                "recent_projects_limit": 10,
            }
        ).encode(),
        json.dumps(
            {
                "format_name": "AceClip.settings",
                "format_version": 1,
                "new_project": {
                    "frame_rate": {"numerator": 30, "denominator": 1},
                    "resolution": {"width": 1920, "height": 1080},
                },
                "recent_projects_limit": 10,
                "tema": "escuro",
            }
        ).encode(),
    ],
)
def test_invalid_settings_preserved_and_defaults_used(store, content, caplog):
    store.settings_path.parent.mkdir(parents=True)
    store.settings_path.write_bytes(content)

    with caplog.at_level(logging.WARNING):
        assert store.load_settings() == AppSettings()

    kept = store.settings_path.with_name("settings.corrupt.json")
    assert kept.read_bytes() == content
    assert not store.settings_path.exists()
    assert any("inválido" in r.getMessage() for r in caplog.records)
    store.save_settings(AppSettings())  # depois disso, volta a gravar normalmente
    assert store.load_settings() == AppSettings()


def test_quarantine_never_overwrites_previous_copy(store):
    folder = store.settings_path.parent
    folder.mkdir(parents=True)
    (folder / "settings.corrupt.json").write_text("antiga", encoding="utf-8")
    store.settings_path.write_text("nova{", encoding="utf-8")

    store.load_settings()

    assert (folder / "settings.corrupt.json").read_text(encoding="utf-8") == "antiga"
    assert (folder / "settings.corrupt-2.json").read_text(encoding="utf-8") == "nova{"


def test_invalid_recent_list_with_duplicates_is_quarantined(store):
    store.recent_projects_path.parent.mkdir(parents=True)
    item = {"path": r"C:\a.aceclip", "name": "A", "last_used_at": "2026-12-05T12:00:00Z"}
    store.recent_projects_path.write_text(
        json.dumps(
            {
                "format_name": "AceClip.recent_projects",
                "format_version": 1,
                "projects": [item, {**item, "path": r"c:\A.ACECLIP"}],
            }
        ),
        encoding="utf-8",
    )

    assert store.load_recent() == RecentProjects()
    assert (store.recent_projects_path.parent / "recent_projects.corrupt.json").exists()


def test_future_version_is_kept_and_never_overwritten(store, caplog):
    store.settings_path.parent.mkdir(parents=True)
    future = b'{"format_name": "AceClip.settings", "format_version": 9, "novo": true}'
    store.settings_path.write_bytes(future)

    with caplog.at_level(logging.WARNING):
        assert store.load_settings() == AppSettings()
    with pytest.raises(PreferencesWriteError, match="versão mais nova"):
        store.save_settings(AppSettings(recent_projects_limit=3))

    assert store.settings_path.read_bytes() == future
    assert any("mais nova" in r.getMessage() for r in caplog.records)


def test_accepts_utf8_bom(store):
    store.save_settings(AppSettings(recent_projects_limit=7))
    store.settings_path.write_bytes(b"\xef\xbb\xbf" + store.settings_path.read_bytes())

    assert store.load_settings().recent_projects_limit == 7


def test_write_failure_raises_oserror_subclass(tmp_path):
    blocker = tmp_path / "arquivo"
    blocker.write_text("x", encoding="utf-8")
    store = JsonPreferencesStore(blocker / "config")  # pai é um arquivo: mkdir falha

    with pytest.raises(PreferencesWriteError) as info:
        store.save_settings(AppSettings())
    assert isinstance(info.value, OSError)


def test_file_names(store, tmp_path):
    assert store.settings_path == tmp_path / "config" / SETTINGS_FILE
    assert store.recent_projects_path == tmp_path / "config" / RECENT_PROJECTS_FILE


def v1_settings(**extra):
    return json.dumps(
        {
            "format_name": "AceClip.settings",
            "format_version": 1,
            "new_project": {
                "frame_rate": {"numerator": 60, "denominator": 1},
                "resolution": {"width": 1080, "height": 1920},
            },
            "recent_projects_limit": 4,
            **extra,
        }
    ).encode()


def test_settings_from_before_the_card_option_keep_their_values(store):
    """Arquivo v1 (antes da Etapa 7.2): valores mantidos, placa no padrão "Automático"."""
    store.settings_path.parent.mkdir(parents=True)
    store.settings_path.write_bytes(v1_settings())
    assert store.load_settings() == AppSettings(
        FrameRate.FPS_60, Resolution.VERTICAL_FULL_HD, 4, export_with_gpu=True
    )
    assert not store.settings_path.with_name("settings.corrupt.json").exists()


def test_card_off_round_trip_and_recent_projects_stay_v1(store):
    store.save_settings(AppSettings(export_with_gpu=False))
    assert store.load_settings().export_with_gpu is False
    store.save_recent(RecentProjects(()))
    data = json.loads(store.recent_projects_path.read_text(encoding="utf-8"))
    assert data["format_version"] == 1


def test_settings_from_before_the_shortcuts_keep_their_values(store):
    data = json.loads(v1_settings())
    store.settings_path.parent.mkdir(parents=True)
    store.settings_path.write_text(
        json.dumps({**data, "format_version": 2, "export": {"use_gpu": False}}), encoding="utf-8"
    )
    assert store.load_settings() == AppSettings(
        FrameRate.FPS_60, Resolution.VERTICAL_FULL_HD, 4, export_with_gpu=False
    )


def test_shortcuts_round_trip_and_unknown_ones_do_not_lose_the_rest(store):
    settings = AppSettings(recent_projects_limit=7, shortcuts=(("split", ("K",)), ("marker", ())))
    store.save_settings(settings)
    assert store.load_settings() == settings
    data = json.loads(store.settings_path.read_text(encoding="utf-8"))
    data["shortcuts"] |= {"do_futuro": ["J"], "play": ["K"], "undo": ["Esc"]}
    store.settings_path.write_text(json.dumps(data), encoding="utf-8")
    loaded = store.load_settings()
    assert loaded.recent_projects_limit == 7
    # "K" já é de uma escolha anterior e "Esc" é reservada: ficam de fora
    keys = [key for _name, group in loaded.shortcuts for key in group]
    assert keys == ["K"] and dict(loaded.shortcuts)["marker"] == ()


def test_card_option_must_be_a_boolean(store):
    data = json.loads(v1_settings())
    store.settings_path.parent.mkdir(parents=True)
    store.settings_path.write_text(
        json.dumps({**data, "format_version": 2, "export": {"use_gpu": "sim"}}), encoding="utf-8"
    )
    assert store.load_settings() == AppSettings()
    assert store.settings_path.with_name("settings.corrupt.json").exists()
