"""O ``AceClip.exe`` gerado por ``scripts\\build.py`` roda sozinho (Etapa 8.1): sem FFmpeg no
PATH e sem ``ACECLIP_FFMPEG_DIR``, usa o FFmpeg da própria pasta e abre o projeto que o
Windows passa com dois cliques. Pulado se o executável não foi gerado."""

import os
import subprocess
import time
from pathlib import Path

import pytest

from app.core.application import shutdown_services
from app.core.bootstrap import bootstrap_runtime
from app.domain.frame_rate import FrameRate
from app.domain.project import Resolution
from app.infrastructure.filesystem import APP_HOME_ENV

pytestmark = pytest.mark.integration
ROOT = Path(__file__).resolve().parents[2]
EXE = ROOT / "dist" / "AceClip" / "AceClip.exe"


@pytest.mark.skipif(not EXE.is_file(), reason="gere com scripts\\build.ps1")
def test_the_built_exe_uses_its_own_ffmpeg_and_opens_the_given_project(tmp_path, isolated_logging):
    project = tmp_path / "dois cliques.aceclip"
    context = bootstrap_runtime({APP_HOME_ENV: str(tmp_path / "fonte")})
    created = context.projects.create("Dois cliques", FrameRate.FPS_30, Resolution.HD_720)
    context.projects.save_as(created, project)
    shutdown_services(context)
    windows = os.environ.get("SYSTEMROOT", r"C:\Windows")
    env = {
        "SystemRoot": windows,
        "PATH": rf"{windows}\System32;{windows}",  # nenhum FFmpeg
        "TEMP": str(tmp_path), "TMP": str(tmp_path),
        APP_HOME_ENV: str(tmp_path / "home"),
        "QT_QPA_PLATFORM": "offscreen",
    }  # fmt: skip
    process = subprocess.Popen([str(EXE), str(project)], env=env, cwd=tmp_path)
    log = tmp_path / "home" / "logs" / "aceclip.log"
    try:
        deadline = time.monotonic() + 60
        text = ""
        while time.monotonic() < deadline and process.poll() is None:
            text = log.read_text(encoding="utf-8") if log.is_file() else ""
            if "Janela principal aberta" in text and "Projeto aberto:" in text:
                break
            time.sleep(0.2)
        assert process.poll() is None, f"o AceClip.exe saiu (código {process.returncode})"
        bundled = EXE.parent / "ffmpeg" / "ffmpeg.exe"
        assert f"FFmpeg: {bundled} (origem: bundled)" in text
        assert f"Projeto aberto: {project}" in text
        assert "sem o filtro" not in text  # o FFmpeg da pasta rodou (whisper e ass)
        assert "Traceback" not in text
        licenses = EXE.parent / "licenses"
        assert (licenses / "AVISOS_DE_TERCEIROS.txt").is_file()
        assert (licenses / "GPL-3.0.txt").is_file() and (licenses / "LGPL-3.0.txt").is_file()
    finally:
        process.kill()
        process.wait(10)


# Existem neste PC por causa de drivers ou de outros programas; um Windows limpo não os tem.
NOT_PART_OF_WINDOWS = (
    "vcruntime",
    "msvcp",
    "concrt",
    "vcomp",
    "python",
    "vulkan-1",
    "opencl",
    "nv",
)


@pytest.mark.skipif(not EXE.is_file(), reason="gere com scripts\\build.ps1")
def test_every_dll_the_app_needs_is_bundled_or_part_of_windows():
    pefile = pytest.importorskip("pefile")
    system = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32"
    binaries = [p for p in EXE.parent.rglob("*") if p.suffix.lower() in (".exe", ".dll", ".pyd")]
    bundled = {p.name.lower() for p in binaries}
    missing = set()
    for binary in binaries:
        with pefile.PE(str(binary), fast_load=True) as pe:
            pe.parse_data_directories([pefile.DIRECTORY_ENTRY["IMAGE_DIRECTORY_ENTRY_IMPORT"]])
            for entry in getattr(pe, "DIRECTORY_ENTRY_IMPORT", []):
                name = entry.dll.decode().lower()
                if name in bundled or name.startswith("api-ms-win-"):
                    continue
                if name.startswith(NOT_PART_OF_WINDOWS) or not (system / name).is_file():
                    missing.add((binary.name, name))
    assert len(binaries) > 20 and not missing, sorted(missing)
