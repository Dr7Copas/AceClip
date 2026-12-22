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
