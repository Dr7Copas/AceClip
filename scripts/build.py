"""Gera ``dist\\AceClip\\AceClip.exe`` (PyInstaller, pasta única) com o FFmpeg ao lado.

Uso: ``.venv\\Scripts\\python.exe scripts\\build.py``. O FFmpeg copiado é o que o app acharia
(``ACECLIP_FFMPEG_DIR`` ou PATH); precisa dos filtros ``whisper`` e ``ass``. A versão vem de
``app.__version__``. A pasta de trabalho ``build\\`` é apagada no fim.
"""

import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from scripts.bundle_licenses import collect  # noqa: E402

from app import __version__  # noqa: E402
from app.infrastructure.ffmpeg.locator import (  # noqa: E402
    FFmpegLicense,
    has_filter,
    locate_ffmpeg,
    probe_installation,
)

NAME = "AceClip"
DIST = ROOT / "dist"
WORK = ROOT / "build"
DATA = ("resources/subtitles/fonts", "resources/icons", "resources/library")
REQUIRED_FILTERS = ("whisper", "ass")


def project_version() -> str:
    return __version__


def version_numbers(version: str) -> tuple[int, int, int, int]:
    parts = [int(part) for part in version.split(".")]
    return (*parts, 0, 0, 0, 0)[:4]  # type: ignore[return-value]


def version_file(version: str) -> str:
    """Recurso de versão do Windows (Propriedades › Detalhes do AceClip.exe)."""
    numbers = version_numbers(version)
    strings = {
        "CompanyName": NAME, "FileDescription": NAME, "FileVersion": version,
        "InternalName": NAME, "LegalCopyright": f"© {NAME}. Todos os direitos reservados.",
        "OriginalFilename": f"{NAME}.exe", "ProductName": NAME, "ProductVersion": version,
    }  # fmt: skip
    entries = ",\n".join(f"        StringStruct('{k}', '{v}')" for k, v in strings.items())
    return f"""VSVersionInfo(
  ffi=FixedFileInfo(filevers={numbers}, prodvers={numbers}, mask=0x3f, flags=0x0,
                    OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)),
  kids=[
    StringFileInfo([StringTable('041604B0', [
{entries}
    ])]),
    VarFileInfo([VarStruct('Translation', [0x0416, 1200])])
  ]
)
"""


def ffmpeg_to_bundle() -> tuple[Path, Path, str]:
    installation = probe_installation(locate_ffmpeg(os.environ))
    binaries = installation.binaries
    if installation.license is FFmpegLicense.NONFREE:
        raise SystemExit(f"{binaries.ffmpeg}: build nonfree, não pode ser redistribuída.")
    missing = [name for name in REQUIRED_FILTERS if not has_filter(binaries.ffmpeg, name)]
    if missing:
        raise SystemExit(f"{binaries.ffmpeg}: faltam os filtros {', '.join(missing)}.")
    print(f"FFmpeg {installation.version} ({installation.license}) de {binaries.ffmpeg.parent}")
    return binaries.ffmpeg, binaries.ffprobe, installation.version


def main() -> int:
    version = project_version()
    ffmpeg, ffprobe, ffmpeg_version = ffmpeg_to_bundle()
    WORK.mkdir(exist_ok=True)
    version_path = WORK / "version_info.txt"
    version_path.write_text(version_file(version), encoding="utf-8")
    pyinstaller = Path(sys.executable).with_name("pyinstaller.exe")
    command = [
        str(pyinstaller), "--noconfirm", "--clean", "--windowed", "--name", NAME,
        "--icon", str(ROOT / "resources" / "icons" / "aceclip.ico"),
        "--version-file", str(version_path),
        "--distpath", str(DIST), "--workpath", str(WORK / "pyinstaller"),
        "--specpath", str(WORK), "--log-level", "WARN",
    ]  # fmt: skip
    for folder in DATA:
        command += ["--add-data", f"{ROOT / folder}{os.pathsep}{folder}"]
    command.append(str(ROOT / "main.py"))
    result = subprocess.run(command, cwd=ROOT, check=False)
    if result.returncode != 0:
        print(f"PyInstaller falhou (código {result.returncode}).", file=sys.stderr)
        return result.returncode
    target = DIST / NAME / "ffmpeg"
    target.mkdir(exist_ok=True)
    for binary in (ffmpeg, ffprobe):
        shutil.copy2(binary, target / f"{binary.stem.lower()}.exe")
    app_dir = DIST / NAME
    collect(app_dir / "licenses", ffmpeg.parent, version, ffmpeg_version, app_dir / "_internal")
    shutil.rmtree(WORK, ignore_errors=True)
    size = sum(f.stat().st_size for f in (DIST / NAME).rglob("*") if f.is_file())
    print(f"{NAME} {version}: {DIST / NAME / (NAME + '.exe')} ({size / 2**20:.0f} MB na pasta)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
