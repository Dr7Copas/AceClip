"""Diagnóstico do ambiente pela linha de comando.

Uso: ``python -m app.core.diagnostics_cli``. Código de saída 1 se houver ERRO.
Não cria pastas nem grava logs.
"""

import sys
from collections.abc import Callable

from app.application.services.environment_report import (
    EnvironmentReport,
    build_environment_report,
)
from app.infrastructure.ffmpeg import find_ffmpeg
from app.infrastructure.filesystem import resolve_app_paths_with_fallback


def _qt_version() -> str | None:
    try:
        import PySide6
    except ImportError:
        return None
    return PySide6.__version__


def collect_report() -> EnvironmentReport:
    version = sys.version_info
    return build_environment_report(
        python_version=(version.major, version.minor, version.micro),
        qt_version=_qt_version(),
        find_ffmpeg=find_ffmpeg,
        resolve_paths=resolve_app_paths_with_fallback,
    )


def main(
    collect: Callable[[], EnvironmentReport] = collect_report,
    write: Callable[[str], object] = print,
) -> int:
    report = collect()
    write("AceClip — diagnóstico do ambiente")
    write(report.format())
    return 1 if report.has_errors else 0


if __name__ == "__main__":
    # O console do Windows pode não ser UTF-8; evita UnicodeEncodeError em "—", "ç" etc.
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(errors="replace")
    raise SystemExit(main())
