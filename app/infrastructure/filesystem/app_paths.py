"""Pastas do AceClip no Windows (configuração, dados, cache e logs).

Padrão:
- configuração: ``%APPDATA%\\AceClip`` (roaming, pequena);
- dados, cache e logs: ``%LOCALAPPDATA%\\AceClip`` (local, pode ser grande, ex.: modelos).

``ACECLIP_HOME`` coloca tudo sob uma única pasta (modo portátil e testes isolados).
Este módulo não depende do Qt.
"""

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path, PureWindowsPath

APP_DIR_NAME = "AceClip"
APP_HOME_ENV = "ACECLIP_HOME"


class AppPathsError(RuntimeError):
    """Configuração de caminhos inválida ou pastas que não puderam ser criadas."""


@dataclass(frozen=True)
class AppPaths:
    config_dir: Path
    data_dir: Path
    cache_dir: Path
    logs_dir: Path

    def all_dirs(self) -> tuple[Path, ...]:
        return (self.config_dir, self.data_dir, self.cache_dir, self.logs_dir)

    def ensure_dirs(self) -> None:
        for directory in self.all_dirs():
            try:
                directory.mkdir(parents=True, exist_ok=True)
            except OSError as error:
                raise AppPathsError(f"Não foi possível criar a pasta {directory}") from error


def paths_under(root: Path) -> AppPaths:
    return AppPaths(
        config_dir=root / "config",
        data_dir=root / "data",
        cache_dir=root / "cache",
        logs_dir=root / "logs",
    )


def resolve_app_paths(environ: Mapping[str, str] = os.environ) -> AppPaths:
    """Calcula as pastas sem criá-las.

    Levanta ``AppPathsError`` se ``ACECLIP_HOME`` for inválido.
    """
    home = environ.get(APP_HOME_ENV, "").strip()
    if home:
        if not _is_absolute(home):
            raise AppPathsError(f"{APP_HOME_ENV} precisa ser um caminho absoluto: {home!r}")
        return paths_under(Path(home))
    return _default_paths(environ)


def resolve_app_paths_with_fallback(
    environ: Mapping[str, str] = os.environ,
) -> tuple[AppPaths, str | None]:
    """Como ``resolve_app_paths``, mas nunca falha: com ``ACECLIP_HOME`` inválido usa o
    padrão e devolve a mensagem para ser registrada depois que os logs estiverem prontos.
    """
    try:
        return resolve_app_paths(environ), None
    except AppPathsError as error:
        fallback = {key: value for key, value in environ.items() if key != APP_HOME_ENV}
        return _default_paths(fallback), f"{error}; usando pastas padrão"


def _default_paths(environ: Mapping[str, str]) -> AppPaths:
    user_home = Path.home()
    roaming = _absolute_or(environ.get("APPDATA"), user_home / "AppData" / "Roaming")
    local = _absolute_or(environ.get("LOCALAPPDATA"), user_home / "AppData" / "Local")
    local_root = local / APP_DIR_NAME
    return AppPaths(
        config_dir=roaming / APP_DIR_NAME,
        data_dir=local_root / "data",
        cache_dir=local_root / "cache",
        logs_dir=local_root / "logs",
    )


def _absolute_or(value: str | None, fallback: Path) -> Path:
    if value and _is_absolute(value.strip()):
        return Path(value.strip())
    return fallback


def _is_absolute(value: str) -> bool:
    # PureWindowsPath: o AceClip é Windows-only; evita que "C:\x" seja tratado como
    # relativo se os testes rodarem em outro sistema.
    return PureWindowsPath(value).is_absolute() or Path(value).is_absolute()
