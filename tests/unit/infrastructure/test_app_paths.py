from pathlib import Path

import pytest

from app.infrastructure.filesystem import (
    APP_HOME_ENV,
    AppPathsError,
    paths_under,
    resolve_app_paths,
    resolve_app_paths_with_fallback,
)

WINDOWS_ENV = {
    "APPDATA": r"C:\Users\Ana\AppData\Roaming",
    "LOCALAPPDATA": r"C:\Users\Ana\AppData\Local",
}


def test_default_paths_split_roaming_and_local():
    paths = resolve_app_paths(WINDOWS_ENV)

    assert paths.config_dir == Path(r"C:\Users\Ana\AppData\Roaming\AceClip")
    assert paths.data_dir == Path(r"C:\Users\Ana\AppData\Local\AceClip\data")
    assert paths.cache_dir == Path(r"C:\Users\Ana\AppData\Local\AceClip\cache")
    assert paths.logs_dir == Path(r"C:\Users\Ana\AppData\Local\AceClip\logs")


def test_missing_or_relative_env_vars_fall_back_to_user_home():
    home = Path.home()
    for environ in ({}, {"APPDATA": "relativo", "LOCALAPPDATA": "  "}):
        paths = resolve_app_paths(environ)
        assert paths.config_dir == home / "AppData" / "Roaming" / "AceClip"
        assert paths.logs_dir == home / "AppData" / "Local" / "AceClip" / "logs"


def test_aceclip_home_puts_everything_under_one_root(tmp_path):
    paths = resolve_app_paths({**WINDOWS_ENV, APP_HOME_ENV: str(tmp_path)})

    assert paths == paths_under(tmp_path)
    assert all(directory.parent == tmp_path for directory in paths.all_dirs())


def test_relative_aceclip_home_is_rejected():
    with pytest.raises(AppPathsError, match="absoluto"):
        resolve_app_paths({APP_HOME_ENV: "portatil"})


def test_fallback_uses_defaults_and_reports_problem():
    paths, warning = resolve_app_paths_with_fallback({**WINDOWS_ENV, APP_HOME_ENV: "portatil"})

    assert paths == resolve_app_paths(WINDOWS_ENV)
    assert warning is not None and "portatil" in warning


def test_fallback_without_problem_has_no_warning(tmp_path):
    _, warning = resolve_app_paths_with_fallback({APP_HOME_ENV: str(tmp_path)})
    assert warning is None


def test_resolve_does_not_create_directories(tmp_path):
    paths = resolve_app_paths({APP_HOME_ENV: str(tmp_path / "novo")})
    assert not any(directory.exists() for directory in paths.all_dirs())


def test_ensure_dirs_creates_all_and_is_idempotent(tmp_path):
    paths = paths_under(tmp_path / "home")
    paths.ensure_dirs()
    paths.ensure_dirs()
    assert all(directory.is_dir() for directory in paths.all_dirs())


def test_ensure_dirs_reports_failure(tmp_path):
    blocker = tmp_path / "arquivo"
    blocker.write_text("x", encoding="utf-8")

    with pytest.raises(AppPathsError):
        paths_under(blocker).ensure_dirs()
