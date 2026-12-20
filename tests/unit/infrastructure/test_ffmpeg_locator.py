from pathlib import Path

import pytest

from app.infrastructure.ffmpeg import (
    FFMPEG_DIR_ENV,
    CommandError,
    CommandResult,
    FFmpegBinaries,
    FFmpegLicense,
    FFmpegNotFoundError,
    FFmpegProbeError,
    locate_ffmpeg,
    probe_installation,
)
from app.infrastructure.ffmpeg.locator import license_from_configuration, parse_configuration

GPL_OUTPUT = (
    "ffmpeg version 9.1-full_build-www.gyan.dev Copyright (c) 2000-2026 the FFmpeg developers\n"
    "built with gcc 16.2.0\n"
    "configuration: --enable-gpl --enable-version3 --enable-nvenc --enable-libx264\n"
)
FFPROBE_OUTPUT = "ffprobe version 9.1 Copyright (c) 2007-2026 the FFmpeg developers\n"


def _make_binaries(directory: Path) -> None:
    directory.mkdir(parents=True, exist_ok=True)
    (directory / "ffmpeg.exe").write_bytes(b"")
    (directory / "ffprobe.exe").write_bytes(b"")


def _no_which(_name):
    return None


class FakeRunner:
    def __init__(self, outputs):
        self.outputs = outputs
        self.calls = []

    def __call__(self, args, timeout):
        self.calls.append((list(args), timeout))
        result = self.outputs[Path(args[0]).stem]
        if isinstance(result, Exception):
            raise result
        return result


# --- localização -----------------------------------------------------------------


def test_env_dir_has_priority(tmp_path):
    env_dir, bundled = tmp_path / "env", tmp_path / "bundled"
    _make_binaries(env_dir)
    _make_binaries(bundled)

    binaries = locate_ffmpeg({FFMPEG_DIR_ENV: str(env_dir)}, bundled, which=lambda n: f"C:/{n}")

    assert binaries == FFmpegBinaries(
        env_dir / "ffmpeg.exe", env_dir / "ffprobe.exe", FFMPEG_DIR_ENV
    )


def test_invalid_env_dir_is_an_error_not_silently_ignored(tmp_path):
    with pytest.raises(FFmpegNotFoundError, match=FFMPEG_DIR_ENV):
        locate_ffmpeg({FFMPEG_DIR_ENV: str(tmp_path)}, which=lambda n: f"C:/{n}")


def test_bundled_dir_before_path(tmp_path):
    _make_binaries(tmp_path)

    binaries = locate_ffmpeg({}, tmp_path, which=lambda n: f"C:/{n}")

    assert binaries.source == "bundled"


def test_incomplete_bundled_dir_falls_back_to_path(tmp_path):
    (tmp_path / "ffmpeg.exe").write_bytes(b"")

    binaries = locate_ffmpeg({}, tmp_path, which=lambda n: f"C:/tools/{n}.exe")

    assert binaries.source == "PATH"
    assert binaries.ffprobe == Path("C:/tools/ffprobe.exe")


def test_missing_binaries_are_named():
    with pytest.raises(FFmpegNotFoundError, match="ffprobe") as error:
        locate_ffmpeg({}, which=lambda n: "C:/ffmpeg.exe" if n == "ffmpeg" else None)
    assert "ffmpeg," not in str(error.value)


def test_nothing_found():
    with pytest.raises(FFmpegNotFoundError, match="ffmpeg, ffprobe"):
        locate_ffmpeg({}, which=_no_which)


# --- versão e licença -------------------------------------------------------------

BINARIES = FFmpegBinaries(Path("C:/f/ffmpeg.exe"), Path("C:/f/ffprobe.exe"), "PATH")


def test_probe_reads_version_license_and_configuration():
    runner = FakeRunner(
        {
            "ffmpeg": CommandResult(0, GPL_OUTPUT, ""),
            "ffprobe": CommandResult(0, FFPROBE_OUTPUT, ""),
        }
    )

    installation = probe_installation(BINARIES, runner)

    assert installation.version == "9.1-full_build-www.gyan.dev"
    assert installation.license is FFmpegLicense.GPL
    assert installation.has_flag("--enable-nvenc")
    assert runner.calls[0][0] == [str(BINARIES.ffmpeg), "-hide_banner", "-version"]
    assert all(timeout > 0 for _, timeout in runner.calls)


@pytest.mark.parametrize(
    ("configuration", "expected"),
    [
        ((), FFmpegLicense.LGPL),
        (("--enable-shared",), FFmpegLicense.LGPL),
        (("--enable-gpl",), FFmpegLicense.GPL),
        (("--enable-gpl", "--enable-nonfree"), FFmpegLicense.NONFREE),
    ],
)
def test_license_from_configuration(configuration, expected):
    assert license_from_configuration(configuration) is expected


def test_parse_configuration_without_line():
    assert parse_configuration("ffmpeg version 1.0\n") == ()


def test_nonzero_exit_is_probe_error():
    runner = FakeRunner(
        {
            "ffmpeg": CommandResult(1, "", "linha 1\nDLL ausente"),
            "ffprobe": CommandResult(0, FFPROBE_OUTPUT, ""),
        }
    )
    with pytest.raises(FFmpegProbeError, match="DLL ausente"):
        probe_installation(BINARIES, runner)


def test_broken_ffprobe_is_probe_error():
    runner = FakeRunner(
        {
            "ffmpeg": CommandResult(0, GPL_OUTPUT, ""),
            "ffprobe": CommandError("Tempo limite de 10.0s excedido"),
        }
    )
    with pytest.raises(FFmpegProbeError, match="Tempo limite"):
        probe_installation(BINARIES, runner)


def test_unrecognized_version_output():
    runner = FakeRunner(
        {
            "ffmpeg": CommandResult(0, "algo inesperado", ""),
            "ffprobe": CommandResult(0, FFPROBE_OUTPUT, ""),
        }
    )
    with pytest.raises(FFmpegProbeError, match="não reconhecida"):
        probe_installation(BINARIES, runner)


def test_filter_detection_reads_the_filter_help():
    from app.infrastructure.ffmpeg import CommandError, CommandResult, has_filter

    calls = []

    def with_whisper(args, timeout):
        calls.append(args)
        return CommandResult(0, "Filter whisper\n  Transcribe audio using whisper.cpp.\n", "")

    assert has_filter(Path("ffmpeg"), "whisper", with_whisper)
    assert calls == [["ffmpeg", "-hide_banner", "-h", "filter=whisper"]]
    unknown = CommandResult(0, "Unknown filter 'whisper'.\n", "")
    assert not has_filter(Path("ffmpeg"), "whisper", lambda args, timeout: unknown)

    def broken(args, timeout):
        raise CommandError("não executou")

    assert not has_filter(Path("ffmpeg"), "whisper", broken)
