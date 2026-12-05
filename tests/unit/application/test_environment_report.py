from pathlib import Path

from app.application.services.environment_report import CheckStatus, build_environment_report
from app.infrastructure.ffmpeg import (
    FFmpegBinaries,
    FFmpegInstallation,
    FFmpegLicense,
    FFmpegNotFoundError,
)
from app.infrastructure.filesystem import paths_under

PATHS = paths_under(Path("C:/AceClipHome"))
BINARIES = FFmpegBinaries(Path("C:/f/ffmpeg.exe"), Path("C:/f/ffprobe.exe"), "PATH")


def _installation(license_):
    return FFmpegInstallation(BINARIES, "9.1", license_, ())


def _report(python=(3, 12, 10), qt="6.12.1", ffmpeg=None, paths_warning=None):
    def find():
        if isinstance(ffmpeg, Exception):
            raise ffmpeg
        return ffmpeg or _installation(FFmpegLicense.LGPL)

    return build_environment_report(python, qt, find, lambda: (PATHS, paths_warning))


def _status(report, name):
    return next(check.status for check in report.checks if check.name == name)


def test_healthy_environment_has_no_errors():
    report = _report()

    assert not report.has_errors
    assert {check.status for check in report.checks} == {CheckStatus.OK}


def test_old_python_is_error():
    report = _report(python=(3, 10, 12))
    assert _status(report, "Python") is CheckStatus.ERROR
    assert report.has_errors


def test_missing_qt_is_error():
    assert _status(_report(qt=None), "PySide6") is CheckStatus.ERROR


def test_missing_ffmpeg_is_error_with_message():
    report = _report(ffmpeg=FFmpegNotFoundError("Não encontrado: ffmpeg"))

    check = next(c for c in report.checks if c.name == "FFmpeg")
    assert check.status is CheckStatus.ERROR
    assert "Não encontrado" in check.detail


def test_gpl_build_is_warning_not_error():
    report = _report(ffmpeg=_installation(FFmpegLicense.GPL))

    assert _status(report, "Licença FFmpeg") is CheckStatus.WARNING
    assert not report.has_errors


def test_paths_warning_is_reported():
    report = _report(paths_warning="ACECLIP_HOME inválido")
    assert _status(report, "Pastas") is CheckStatus.WARNING


def test_format_lists_every_check():
    report = _report()
    text = report.format()
    assert all(check.name in text for check in report.checks)
    assert text.count("\n") == len(report.checks) - 1
