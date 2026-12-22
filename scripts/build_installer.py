"""Gera ``dist\\installer\\AceClip_Setup.exe`` a partir de ``dist\\AceClip`` (Inno Setup 6).

Uso: ``.venv\\Scripts\\python.exe scripts\\build_installer.py``, depois de ``scripts\\build.py``.
"""

import hashlib
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from app import __version__  # noqa: E402

SCRIPT = ROOT / "installer" / "aceclip.iss"
SETUP = ROOT / "dist" / "installer" / "AceClip_Setup.exe"


def find_compiler() -> Path | None:
    bases = (
        Path(os.environ.get("LOCALAPPDATA", "")) / "Programs",
        Path(os.environ.get("PROGRAMFILES(X86)", "")),
        Path(os.environ.get("PROGRAMFILES", "")),
    )
    candidates = (base / "Inno Setup 6" / "ISCC.exe" for base in bases)
    return next((path for path in candidates if path.is_file()), None)


def main() -> int:
    if not (ROOT / "dist" / "AceClip" / "AceClip.exe").is_file():
        print("Falta dist\\AceClip: rode scripts\\build.ps1 antes.", file=sys.stderr)
        return 1
    compiler = find_compiler()
    if compiler is None:
        print("Inno Setup 6 não encontrado (winget: JRSoftware.InnoSetup).", file=sys.stderr)
        return 1
    result = subprocess.run(
        [str(compiler), "/Qp", f"/DMyAppVersion={__version__}", str(SCRIPT)], check=False
    )
    if result.returncode != 0:
        print(f"Inno Setup falhou (código {result.returncode}).", file=sys.stderr)
        return result.returncode
    with SETUP.open("rb") as file:
        digest = hashlib.file_digest(file, "sha256").hexdigest()
    print(f"AceClip {__version__}: {SETUP} ({SETUP.stat().st_size / 2**20:.0f} MB)")
    print(f"SHA-256: {digest}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
