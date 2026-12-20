"""Localiza ``ffmpeg``/``ffprobe`` e lê versão e licença da build.

Ordem de busca: ``ACECLIP_FFMPEG_DIR`` → pasta empacotada com o app (se informada) → PATH.
Não valida encoders: listar um encoder não significa que ele funciona (ver DECISIONS.md).
"""

import os
import re
import shutil
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from enum import StrEnum
from pathlib import Path

from app.infrastructure.ffmpeg.process import CommandError, CommandRunner, run_command

FFMPEG_DIR_ENV = "ACECLIP_FFMPEG_DIR"
VERSION_TIMEOUT_SECONDS = 10.0

_VERSION_RE = re.compile(r"^(ffmpeg|ffprobe) version (\S+)", re.MULTILINE)
_CONFIGURATION_RE = re.compile(r"^configuration:(.*)$", re.MULTILINE)

Which = Callable[[str], str | None]


class FFmpegLicense(StrEnum):
    LGPL = "LGPL"
    GPL = "GPL"
    NONFREE = "nonfree"  # build não redistribuível


class FFmpegNotFoundError(RuntimeError):
    pass


class FFmpegProbeError(RuntimeError):
    pass


@dataclass(frozen=True)
class FFmpegBinaries:
    ffmpeg: Path
    ffprobe: Path
    source: str  # "ACECLIP_FFMPEG_DIR", "bundled" ou "PATH"


@dataclass(frozen=True)
class FFmpegInstallation:
    binaries: FFmpegBinaries
    version: str
    license: FFmpegLicense
    configuration: tuple[str, ...]

    def has_flag(self, flag: str) -> bool:
        return flag in self.configuration


def locate_ffmpeg(
    environ: Mapping[str, str] = os.environ,
    bundled_dir: Path | None = None,
    which: Which = shutil.which,
) -> FFmpegBinaries:
    env_dir = environ.get(FFMPEG_DIR_ENV, "").strip()
    if env_dir:
        binaries = _binaries_in(Path(env_dir), FFMPEG_DIR_ENV)
        if binaries is None:
            raise FFmpegNotFoundError(
                f"{FFMPEG_DIR_ENV}='{env_dir}' não contém ffmpeg.exe e ffprobe.exe"
            )
        return binaries

    if bundled_dir is not None:
        binaries = _binaries_in(bundled_dir, "bundled")
        if binaries is not None:
            return binaries

    ffmpeg, ffprobe = which("ffmpeg"), which("ffprobe")
    if ffmpeg and ffprobe:
        return FFmpegBinaries(Path(ffmpeg), Path(ffprobe), "PATH")

    missing = [name for name, found in (("ffmpeg", ffmpeg), ("ffprobe", ffprobe)) if not found]
    raise FFmpegNotFoundError(
        f"Não encontrado: {', '.join(missing)}. Instale (winget install --id Gyan.FFmpeg -e) "
        f"ou defina {FFMPEG_DIR_ENV}."
    )


def probe_installation(
    binaries: FFmpegBinaries, runner: CommandRunner = run_command
) -> FFmpegInstallation:
    ffmpeg_output = _version_output(binaries.ffmpeg, runner)
    _version_output(binaries.ffprobe, runner)  # garante que o ffprobe também executa

    match = _VERSION_RE.search(ffmpeg_output)
    if match is None:
        raise FFmpegProbeError(f"Saída de versão não reconhecida: {binaries.ffmpeg}")

    configuration = parse_configuration(ffmpeg_output)
    return FFmpegInstallation(
        binaries=binaries,
        version=match.group(2),
        license=license_from_configuration(configuration),
        configuration=configuration,
    )


def find_ffmpeg(
    environ: Mapping[str, str] = os.environ,
    bundled_dir: Path | None = None,
    which: Which = shutil.which,
    runner: CommandRunner = run_command,
) -> FFmpegInstallation:
    return probe_installation(locate_ffmpeg(environ, bundled_dir, which), runner)


def parse_configuration(version_output: str) -> tuple[str, ...]:
    match = _CONFIGURATION_RE.search(version_output)
    return tuple(match.group(1).split()) if match else ()


def has_filter(ffmpeg: Path, name: str, runner: CommandRunner = run_command) -> bool:
    """O FFmpeg tem o filtro ``name``? (o ``whisper`` só existe em builds recentes com ele)."""
    try:
        result = runner(
            [str(ffmpeg), "-hide_banner", "-h", f"filter={name}"], VERSION_TIMEOUT_SECONDS
        )
    except CommandError:
        return False
    return result.returncode == 0 and f"Filter {name}" in result.stdout


def license_from_configuration(configuration: tuple[str, ...]) -> FFmpegLicense:
    if "--enable-nonfree" in configuration:
        return FFmpegLicense.NONFREE
    if "--enable-gpl" in configuration:
        return FFmpegLicense.GPL
    return FFmpegLicense.LGPL


def _binaries_in(directory: Path, source: str) -> FFmpegBinaries | None:
    ffmpeg, ffprobe = directory / "ffmpeg.exe", directory / "ffprobe.exe"
    if ffmpeg.is_file() and ffprobe.is_file():
        return FFmpegBinaries(ffmpeg, ffprobe, source)
    return None


def _version_output(executable: Path, runner: CommandRunner) -> str:
    try:
        result = runner([str(executable), "-hide_banner", "-version"], VERSION_TIMEOUT_SECONDS)
    except CommandError as error:
        raise FFmpegProbeError(str(error)) from error
    if result.returncode != 0:
        detail = result.stderr.strip().splitlines()[-1:] or ["sem detalhes"]
        raise FFmpegProbeError(
            f"{executable.name} saiu com código {result.returncode}: {detail[0]}"
        )
    return result.stdout
