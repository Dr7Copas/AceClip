"""Relatório de diagnóstico do ambiente (Python, Qt, FFmpeg, pastas).

As fontes de informação são injetadas, para que o relatório seja testável sem
depender da máquina. Não faz validação de encoders (etapa futura).
"""

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum

from app.infrastructure.ffmpeg import (
    FFmpegInstallation,
    FFmpegLicense,
    FFmpegNotFoundError,
    FFmpegProbeError,
)
from app.infrastructure.filesystem import AppPaths

MIN_PYTHON = (3, 11)


class CheckStatus(StrEnum):
    OK = "OK"
    WARNING = "AVISO"
    ERROR = "ERRO"


@dataclass(frozen=True)
class EnvironmentCheck:
    name: str
    status: CheckStatus
    detail: str


@dataclass(frozen=True)
class EnvironmentReport:
    checks: tuple[EnvironmentCheck, ...]

    @property
    def has_errors(self) -> bool:
        return any(check.status is CheckStatus.ERROR for check in self.checks)

    def format(self) -> str:
        width = max((len(check.name) for check in self.checks), default=0)
        lines = [
            f"[{check.status.value:<5}] {check.name:<{width}}  {check.detail}"
            for check in self.checks
        ]
        return "\n".join(lines)


def build_environment_report(
    python_version: tuple[int, int, int],
    qt_version: str | None,
    find_ffmpeg: Callable[[], FFmpegInstallation],
    resolve_paths: Callable[[], tuple[AppPaths, str | None]],
) -> EnvironmentReport:
    checks = [
        _check_python(python_version),
        _check_qt(qt_version),
        *_check_ffmpeg(find_ffmpeg),
        _check_paths(resolve_paths),
    ]
    return EnvironmentReport(tuple(checks))


def _check_python(version: tuple[int, int, int]) -> EnvironmentCheck:
    text = ".".join(map(str, version))
    if version[:2] < MIN_PYTHON:
        minimum = ".".join(map(str, MIN_PYTHON))
        return EnvironmentCheck("Python", CheckStatus.ERROR, f"{text} (mínimo {minimum})")
    return EnvironmentCheck("Python", CheckStatus.OK, text)


def _check_qt(version: str | None) -> EnvironmentCheck:
    if version is None:
        return EnvironmentCheck("PySide6", CheckStatus.ERROR, "não instalado")
    return EnvironmentCheck("PySide6", CheckStatus.OK, version)


def _check_ffmpeg(find: Callable[[], FFmpegInstallation]) -> list[EnvironmentCheck]:
    try:
        installation = find()
    except (FFmpegNotFoundError, FFmpegProbeError) as error:
        return [EnvironmentCheck("FFmpeg", CheckStatus.ERROR, str(error))]

    binaries = installation.binaries
    checks = [
        EnvironmentCheck(
            "FFmpeg",
            CheckStatus.OK,
            f"{installation.version} ({binaries.source}) {binaries.ffmpeg}",
        ),
        EnvironmentCheck("ffprobe", CheckStatus.OK, str(binaries.ffprobe)),
    ]
    if installation.license is FFmpegLicense.LGPL:
        checks.append(EnvironmentCheck("Licença FFmpeg", CheckStatus.OK, "LGPL"))
    else:
        checks.append(
            EnvironmentCheck(
                "Licença FFmpeg",
                CheckStatus.WARNING,
                f"{installation.license.value}: adequada para desenvolvimento; "
                "build de distribuição ainda não decidida (DECISIONS.md)",
            )
        )
    return checks


def _check_paths(resolve: Callable[[], tuple[AppPaths, str | None]]) -> EnvironmentCheck:
    paths, warning = resolve()
    detail = f"config={paths.config_dir} | dados/cache/logs em {paths.logs_dir.parent}"
    if warning:
        return EnvironmentCheck("Pastas", CheckStatus.WARNING, f"{warning}. {detail}")
    return EnvironmentCheck("Pastas", CheckStatus.OK, detail)
